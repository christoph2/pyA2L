/*
    pySART - Simplified AUTOSAR-Toolkit for Python.

    (C) 2023-2024 by Christoph Schueler <cpu12.gems.googlemail.com>

    All Rights Reserved

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

    This program is distributed in the hope that it will be useful,
    but WITHOUT ANY WARRANTY; without even the implied warranty of
    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
    GNU General Public License for more details.

    You should have received a copy of the GNU General Public License along
    with this program; if not, write to the Free Software Foundation, Inc.,
    51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.

    s. FLOSS-EXCEPTION.txt
*/

#if !defined(__PREPROCESSOR_HPP)
    #define __PREPROCESSOR_HPP
    #define _CRT_SECURE_NO_WARNINGS
    #include <algorithm>
    #include <cassert>
    #include <cstdio>
    #include <cstdlib>
    #include <cstring>
    #include <filesystem>
    #include <fstream>
    #include <iostream>
    #include <iterator>
    #include <map>
    #include <optional>
    #include <regex>
    #include <tuple>
    #include <vector>

namespace fs = std::filesystem;

    #include "ifdata.hpp"
    #include "line_map.hpp"
    #include "logger.hpp"
    #include "tempfile.hpp"
    #include "token_stream.hpp"
    #include "tokenizer.hpp"
    #include "utils.hpp"

struct Filenames {
    Filenames()                            = default;
    Filenames(const Filenames&)            = default;
    Filenames(Filenames&&)                 = default;
    Filenames& operator=(const Filenames&) = default;
    Filenames& operator=(Filenames&&)      = default;

    Filenames(const std::string& _a2l, const std::string& _aml, const std::string& _ifdata) :
        a2l(_a2l), aml(_aml), ifdata(_ifdata) {
    }

    std::string a2l;
    std::string aml;
    std::string ifdata;
};

using preprocessor_result_t = std::tuple<Filenames, LineMap, IfDataReader>;

class Preprocessor {
   public:

    // Suffixes used for temporary files; files are created in the system temp directory.
    const std::string A2L_TMP    = "_A2L.tmp";
    const std::string AML_TMP    = "_AML.tmp";
    const std::string IFDATA_TMP = "_IFDATA.tmp";

    explicit Preprocessor(spdlog::level::level_enum log_level, std::vector<std::string> configured_paths = {}) :
        tmp_a2l(A2L_TMP, true),
        tmp_aml(AML_TMP),
        tmp_ifdata(IFDATA_TMP, true),
        a2l_token_writer(tmp_a2l),
        ifdata_builder{ tmp_ifdata.handle() },
        m_finalized(false) {
        get_include_paths_from_env();
        include_paths.insert(include_paths.begin(), configured_paths.begin(), configured_paths.end());
        m_filenames.a2l    = tmp_a2l.abs_path();
        m_filenames.aml    = tmp_aml.abs_path();
        m_filenames.ifdata = tmp_ifdata.abs_path();
        m_logger           = create_logger("preprocessor", log_level);
    }

    // Delete copy constructor
    Preprocessor(const Preprocessor&) = delete;

    // Delete copy assignment operator
    Preprocessor& operator=(const Preprocessor&) = delete;

    // Move constructor
    Preprocessor(Preprocessor&& other) noexcept :
        tmp_a2l(std::move(other.tmp_a2l)),
        tmp_aml(std::move(other.tmp_aml)),
        tmp_ifdata(std::move(other.tmp_ifdata)),
        a2l_token_writer(std::move(other.a2l_token_writer)),
        ifdata_builder(std::move(other.ifdata_builder)),
        m_logger(std::move(other.m_logger)),
        m_filenames(std::move(other.m_filenames)),
        include_paths(std::move(other.include_paths)),
        line_offset(other.line_offset),
        a2ml(other.a2ml),
        m_finalized(other.m_finalized),
        line_map(std::move(other.line_map)) {
        // Mark the moved-from object as finalized to prevent double-close
        other.m_finalized = true;
    }

    // Move assignment operator
    Preprocessor& operator=(Preprocessor&& other) noexcept {
        if (this != &other) {
            // Close current resources
            close();

            // Move resources from other
            tmp_a2l          = std::move(other.tmp_a2l);
            tmp_aml          = std::move(other.tmp_aml);
            tmp_ifdata       = std::move(other.tmp_ifdata);
            a2l_token_writer = std::move(other.a2l_token_writer);
            ifdata_builder   = std::move(other.ifdata_builder);
            m_logger         = std::move(other.m_logger);
            m_filenames      = std::move(other.m_filenames);
            include_paths    = std::move(other.include_paths);
            line_offset      = other.line_offset;
            a2ml             = other.a2ml;
            m_finalized      = other.m_finalized;
            line_map         = std::move(other.line_map);

            // Mark the moved-from object as finalized to prevent double-close
            other.m_finalized = true;
        }
        return *this;
    }

    ~Preprocessor() {
        close();
    }

    void close() noexcept {
        if (!m_finalized) {
            try {
                tmp_a2l.close();
                tmp_aml.close();
                tmp_ifdata.close();
            } catch (...) {
                // Suppress any exceptions during cleanup
                // Log error if logger is available
                if (m_logger) {
                    m_logger->error("Exception during close operation");
                }
            }
            m_finalized = true;
        }
    }

    preprocessor_result_t process(const std::string& filename, const std::string& encoding) {
        _process_file(filename);
        return {
            m_filenames, line_map, IfDataReader{ m_filenames.ifdata, ifdata_builder }
        };
    }

    void finalize() noexcept {
        // Don't call spdlog::shutdown() here as it affects all loggers globally
        close();
    }

    LineMap line_map{};

   protected:

    template<typename Stream>
    void skip_bom(Stream& fs) const noexcept {
        const unsigned char boms[]{ 0xef, 0xbb, 0xbf };
        bool                have_bom{ true };
        for (const auto& c : boms) {
            if ((unsigned char)fs.get() != c)
                have_bom = false;
        }
        if (!have_bom)
            fs.seekg(0);
    }

    void _process_file(const std::string& filename) {
        uint64_t           start_line_number = 1;
        fs::path           path{ filename };
        auto               abs_pth = fs::absolute(path);
        std::ifstream      file(abs_pth, std::ios::binary);
        bool               begin       = false;
        bool               end         = false;
        bool               ifdata      = false;
        bool               ifdata_name = false;
        bool               collect{ false };
        bool               include     = false;
        uint8_t            skip_tokens = 0;
        std::vector<Token> collected_tokens{};
        bool               suppress_comments{ true };

        if (line_map.contains(abs_pth.string())) {
            throw std::runtime_error(
                "[ERROR (pya2l.Preprocessor)]  Circular "
                "dependency to include file '" +
                abs_pth.string() + "'."
            );
        }

        if (file.is_open()) {
            m_logger->info("Preprocessing and tokenizing '{}'.", filename);
            std::size_t end_line{ 0 };

            skip_bom(file);

            for (const auto& token : tokenizer(file)) {
                if (skip_tokens > 0) {
                    if (token.token_class() != TokenClass::COMMENT) {
                        skip_tokens--;
                    }
                } else {
                    end_line = token.line_numbers().end_line;
                }
                if (token.token_class() == TokenClass::COMMENT) {
                    const auto lines      = split(token.payload(), '\n');
                    auto       line_count = lines.size();
                    for (const auto& line : lines) {
                        if (a2ml == true) {
                            if (suppress_comments) {
                                tmp_aml() << std::string(line.length(), ' ');
                            } else {
                                tmp_aml() << line;
                            }
                        }
                        if (--line_count > 0) {
                            if (a2ml == true) {
                                tmp_aml() << std::endl;
                            }
                        }
                    }
                } else if ((token.token_class() == TokenClass::REGULAR) || (token.token_class() == TokenClass::STRING)) {
                    if (end == true) {
                        if (token.payload() == "A2ML") {
                            a2ml = false;
                            //                     tmp_aml() << token.payload();
                            for (const auto& item : collected_tokens) {
                                // tmp_a2l() << item.payload();
                                a2l_token_writer << item;
                                // tmp_aml() << item.payload();
                            }
                            tmp_aml() << "A2ML";
                        } else if (token.payload() == "IF_DATA") {
                            ifdata = false;
                            ifdata_builder.add_token(token);
                            ifdata_builder.finalize();
                            for (const auto& item : collected_tokens) {
                                // tmp_a2l() << item.payload();
                                a2l_token_writer << item;
                            }
                        } else {
                            for (const auto& item : collected_tokens) {
                                if (item.token_class() == TokenClass::REGULAR) {
                                    // tmp_a2l() << std::string(item.payload().length(), ' ');
                                } else if (item.token_class() == TokenClass::WHITESPACE) {
                                    // tmp_a2l() << item.payload();
                                    // a2l_token_writer << item;
                                }
                            }
                        }
                        collected_tokens.clear();
                        collect = false;
                        end     = false;
                    }
                    if (a2ml == true && !include && token.payload() != "/include") {
                        if (token.token_class() == TokenClass::STRING) {
                            // tmp_aml() << "\"" << token.payload() << "\"";
                            tmp_aml() << token.payload();
                        } else {
                            tmp_aml() << token.payload();
                        }
                        if (token.payload() == "/end") {
                            end = true;
                            collected_tokens.push_back(token);
                            collect = true;
                        }
                    } else if (ifdata == true) {
                        ifdata_builder.add_token(token);
                        if (token.payload() == "/end") {
                            collected_tokens.push_back(token);
                            collect = true;
                            end     = true;
                        }
                    }
                    if (include == true) {
                        auto _fn = token.payload();
						trim(_fn);

						if (const auto incl_file = locate_file(_fn, path.parent_path().string()); incl_file.has_value()) {
                            const auto length = (end_line - start_line_number);
                            update_line_map(abs_pth, line_offset, line_offset + length - 1, start_line_number, end_line - 1);
                            line_offset += length;
                            m_logger->info("Including '{}'.", incl_file.value().string());
                            _process_file(incl_file.value().string());
                        } else {
                            throw std::runtime_error(
                                "[ERROR (pya2l.Preprocessor)]  Could "
                                "not locate include file '" +
                                _fn + "'."
                            );
                        }
                        include = false;
                        line_offset++;
                        start_line_number = token.line_numbers().end_line + 1;
                        skip_tokens       = 2;
                    }
                    if (token.payload() == "/include") {
                        include = true;
                    }
                    if (ifdata == true || a2ml == true) {
                        if (end == false) {
                            if (ifdata_name == true) {
                                // tmp_a2l() << token.payload();
                                a2l_token_writer << token;
                                ifdata_name = false;
                            } else {
                                // tmp_a2l() << std::string(token.payload().length(), ' ');
                            }
                        }
                    } else {
                        if ((include == false) && (skip_tokens == 0)) {
                            // tmp_a2l() << token.payload();

                            a2l_token_writer << token;
                        }
                    }
                    if (begin) {
                        begin   = false;
                        collect = false;
                        collected_tokens.push_back(token);
                        if (token.payload() == "A2ML") {
                            a2ml = true;
                            for (const auto& item : collected_tokens) {
                                tmp_aml() << item.payload();
                            }
                        } else if (token.payload() == "IF_DATA") {
                            ifdata      = true;
                            ifdata_name = true;
                            for (auto& item : collected_tokens) {
                                ifdata_builder.add_token(item);
                            }
                        }
                        collected_tokens.clear();
                    }
                    if ((token.payload() == "/begin") && (ifdata == false)) {
                        begin   = true;
                        collect = true;
                        collected_tokens.push_back(token);
                    }
                } else if (token.token_class() == TokenClass::WHITESPACE) {
                    if ((end == false) && (include == false) && (skip_tokens == 0)) {
                        // tmp_a2l() << token.payload();
                        // a2l_token_writer << token;
                    }
                    if (collect == true) {
                        collected_tokens.push_back(token);
                    }
                    if (a2ml == true) {
                        tmp_aml() << token.payload();
                    } else if (ifdata == true) {
                        ifdata_builder.add_token(token);
                    }
                }
            }
            const auto length = (end_line - start_line_number);
            update_line_map(abs_pth, line_offset, line_offset + length, start_line_number, end_line);
            line_offset += length;
        } else {
            throw std::runtime_error("[ERROR (pya2l.Preprocessor)]  Could not open file: '" + abs_pth.string() + "'");
        }
    }

    std::string shorten_file_name(const fs::path& file_name) const noexcept {
        if (file_name.parent_path() == fs::current_path()) {
            return file_name.filename().string();
        } else {
            return file_name.string();
        }
    }

    void update_line_map(
        const fs::path& path, uint64_t abs_start, uint64_t abs_end, uint64_t rel_start, uint64_t rel_end
    ) noexcept {
        const auto key = shorten_file_name(path);
        line_map.add_entry(path.string(), abs_start, abs_end, rel_start, rel_end);
    }

    void get_include_paths_from_env() noexcept {
        const auto var = get_env_var("ASAP_INCLUDE");
        include_paths  = split_path(var);
    }

    std::optional<fs::path> locate_file(const std::string& file_name, const std::string& additional_path) const {
        std::vector<std::string> paths{};
        paths.reserve(include_paths.size() + 2);  // Reserve space to avoid reallocations

        paths.push_back(fs::current_path().string());
        paths.push_back(additional_path);
        paths.insert(paths.end(), include_paths.begin(), include_paths.end());

        for (const auto& include_path : paths) {
            const auto fn(fs::path(include_path) / fs::path(file_name));
            if (fs::exists(fn)) {
                return fn;
            }
        }
        return std::nullopt;
    }

   private:

    std::shared_ptr<spdlog::logger> m_logger;
    TempFile                        tmp_a2l;
    TempFile                        tmp_aml;
    TempFile                        tmp_ifdata;
    TokenWriter                     a2l_token_writer;
    IfDataBuilder                   ifdata_builder;
    Filenames                       m_filenames{};
    std::vector<std::string>        include_paths{};
    std::size_t                     line_offset{ 1 };
    bool                            a2ml{ false };
    bool                            m_finalized{ false };
};

#endif  // __PREPROCESSOR_HPP
