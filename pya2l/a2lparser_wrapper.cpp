#include <pybind11/functional.h>
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <new>
#include <sstream>
#include <type_traits>

#include "a2lparser.hpp"
#include "parser.hpp"
#include "preprocessor.hpp"
#include "sysconsts.hpp"
#include "unmarshal.hpp"

namespace py = pybind11;

std::string ValueContainer::s_encoding{ "ascii" };


auto convert_loglevel(const std::string& level) -> spdlog::level::level_enum {
    spdlog::level::level_enum result = spdlog::level::level_enum::warn;

	if (level == "CRITICAL") {
		result = spdlog::level::critical;
	} else if (level == "FATAL") {
		result = spdlog::level::critical;
	} else if (level == "ERROR") {
		result = spdlog::level::err;
	} else if (level == "WARN") {
		result = spdlog::level::warn;
	} else if (level == "WARNING") {
		result = spdlog::level::warn;
	} else if (level == "INFO") {
		result = spdlog::level::info;
	} else if (level == "DEBUG") {
		result = spdlog::level::debug;
	}
	return result;
}


inline auto unicode_decode(std::string_view value, const char * encoding) -> py::str {
	py::handle py_s = PyUnicode_Decode(value.data(), value.length(), encoding, "strict");
    if (!py_s) {
		throw py::error_already_set();
    }
    return py::reinterpret_steal<py::str>(py_s);
}

py::object convert_table_value(const AsamVariantType& value, const char* encoding) {
    return std::visit(
        [encoding](const auto& item) -> py::object {
            using value_type = std::decay_t<decltype(item)>;
            if constexpr (std::is_same_v<value_type, std::string>) {
                return unicode_decode(item, encoding);
            } else {
                return py::cast(item);
            }
        },
        value
    );
}

auto parse(const std::string& file_name, const std::string& encoding, const std::string& log_level,
           const std::vector<std::string>& include_dirs) -> py::tuple {
	auto logger = create_logger("a2l", convert_loglevel(log_level));
	Preprocessor p{ convert_loglevel(log_level), include_dirs };
	py::list converted_tables{};

    std::chrono::steady_clock::time_point start1 = std::chrono::steady_clock::now();
    const auto res                   = p.process(file_name, encoding);
    const auto [fns, linemap, ifdr] = res;
    p.finalize();
    std::chrono::steady_clock::time_point stop1 = std::chrono::steady_clock::now();
    logger->info("Elapsed Time: {}[s]", (std::chrono::duration_cast<std::chrono::milliseconds>(stop1 - start1).count()) / 1000.0);

    std::chrono::steady_clock::time_point start2 = std::chrono::steady_clock::now();
	logger->info("Start parsing...");
    auto parser = A2LParser(res, fns.a2l, encoding, convert_loglevel(log_level));
    auto counter = parser.get_keyword_counter();
    // Move out values and tables to avoid deep-copying the entire tree.
    auto values = parser.take_values();
    auto raw_tables = parser.take_tables();
    std::chrono::steady_clock::time_point stop2 = std::chrono::steady_clock::now();
    logger->info("Elapsed Time: {}[s]", (std::chrono::duration_cast<std::chrono::milliseconds>(stop2 - start2).count()) / 1000.0);
    logger->info("Number of keywords: {}", counter);
	for (const auto&[tp, name, rows]: raw_tables) {
		const auto& tpt = unicode_decode(tp, encoding.c_str());
		const auto& namet = unicode_decode(name, encoding.c_str());
		py::list result;
		for (const auto& row: rows) {
			py::list fixed_row;
			for (const auto& column: row) {
				fixed_row.append(convert_table_value(column, encoding.c_str()));
			}
			result.append(std::move(fixed_row));
		}
		converted_tables.append(py::make_tuple(tpt, namet, std::move(result)));
	}
	auto aml_data = parse_aml(fns.aml);

    return py::make_tuple(counter, std::move(values), std::move(converted_tables), std::move(aml_data));
}

/// Wrapper that retries once after triggering the Python cyclic GC on bad_alloc.
/// Accumulated SQLAlchemy session cycles (held by Python's GC) can exhaust the
/// process heap on memory-constrained CI runners.  A single PyGC_Collect() call
/// usually reclaims enough memory for the retry to succeed.
auto parse_with_gc_retry(const std::string& file_name, const std::string& encoding, const std::string& log_level,
                         const std::vector<std::string>& include_dirs)
    -> py::tuple
{
    try {
        return parse(file_name, encoding, log_level, include_dirs);
    } catch (const std::bad_alloc&) {
        // Trigger Python's cyclic garbage collector to reclaim SQLAlchemy session
        // cycles that CPython's reference counter alone cannot free.  This releases
        // the heap pressure so the subsequent retry can allocate successfully.
        PyGC_Collect();
        return parse(file_name, encoding, log_level, include_dirs);
    }
}

template<typename... Ts>
struct Overload : Ts... {
    using Ts::operator()...;
};



Node unmarshal(const py::bytes& data) {
	std::stringstream inbuf{data};
    auto unm    = Unmarshaller(inbuf);
    return unm.run();
}


PYBIND11_MODULE(a2lparser_ext, m) {
    m.def("parse", &parse_with_gc_retry, py::arg("file_name"), py::arg("encoding"), py::arg("log_level"),
          py::arg("include_dirs") = std::vector<std::string>{}, py::return_value_policy::move);
    m.def("process_sys_consts", &process_sys_consts, py::return_value_policy::move);
	m.def("unmarshal", &unmarshal, py::return_value_policy::move);
	// m.def("ifdata_lexer", &ifdata_lexer, py::return_value_policy::move);

    py::class_<AmlData>(m, "AmlData")
        .def(py::init<const std::string&, const std::string&>())
        .def_property_readonly("text", &AmlData::get_text)
        .def_property_readonly("parsed", [](const AmlData& self) {
            return py::bytes(self.parsed);
        })
    ;

    py::class_<ValueContainer>(m, "ValueContainer")
        .def(py::init<std::string_view>(), py::arg("name"))
        .def("get_name", &ValueContainer::get_name)
        .def("get_keywords", &ValueContainer::get_keywords)
        .def("get_parameters", &ValueContainer::get_parameters)
		.def_property_readonly("multiple_values", [](const ValueContainer& self) {
			std::vector<AsamVariantType> result{};
			auto        encoding = ValueContainer::get_encoding().c_str();

			for (const auto& elem: self.get_multiple_values()) {
			if (std::holds_alternative<std::string>(elem)) {
				result.emplace_back(unicode_decode(std::get<std::string>(elem), encoding));
			} else {
				result.emplace_back(elem);
			}
			}
			return result;
		})
        .def_property_readonly(
            "if_data",
            [](const ValueContainer& self) {
                py::list result;
                const auto& if_data = self.get_if_data();
                for (const auto& section : if_data) {
                    result.append(py::bytes(section));
                }
                return result;
            }
        )
        .def_property_readonly("parameters", [](const ValueContainer& self) {
            py::list result;

            auto encoding = ValueContainer::get_encoding().c_str();
#if !defined(__APPLE__)
            auto ItemGetter = Overload{

                [&result, encoding](const std::string& value) {
                    py::handle py_s = PyUnicode_Decode(value.data(), value.length(), encoding, "strict");
                    if (!py_s) {
                        throw py::error_already_set();
                    }
                    result.append(py::reinterpret_steal<py::str>(py_s));
                },
                [&result](auto value) { result.append(value); },
            };
#endif
            for (const auto& value : self.get_parameters()) {
#if defined(__APPLE__)
                if (std::holds_alternative<std::string>(value)) {
                    auto raw_value = std::get<std::string>(value);

                    py::handle py_s = PyUnicode_Decode(raw_value.data(), raw_value.length(), encoding, "strict");
                    if (!py_s) {
                        throw py::error_already_set();
                    }
                    result.append(py::reinterpret_steal<py::str>(py_s));
                } else if (std::holds_alternative<unsigned long long>(value)) {
                    result.append(std::get<unsigned long long>(value));
                } else if (std::holds_alternative<signed long long>(value)) {
                    result.append(std::get<signed long long>(value));
                } else if (std::holds_alternative<long double>(value)) {
                    result.append(std::get<long double>(value));
                }
#else
                std::visit(ItemGetter, value);
#endif
            }
            return result;
        });

	py::class_<Node>(m, "Node")
		.def(py::init<>())
		.def_property_readonly("value", &Node::value)
		.def_property_readonly("list", &Node::list)
		.def_property_readonly("map", &Node::map, py::return_value_policy::copy)
		.def_property_readonly("aml_type", &Node::aml_type)
		.def_property_readonly("node_type", &Node::node_type)
		.def_property_readonly("content", &Node::get_content)
		.def("find_block", &Node::find_block)
		.def("member_or_type", &Node::member_or_type)
		.def("find_tag", &Node::find_tag)
		.def_property_readonly("tag", &Node::get_tag)
		.def_property_readonly("multiple", &Node::is_multiple)
		.def_property_readonly("type", &Node::get_type)
		.def_property_readonly("members", &Node::get_members)
		.def_property_readonly("tagged_struct_members", &Node::get_tagged_struct_members)
	;

	py::enum_<Node::NodeType>(m, "NodeType")
		.value("TERMINAL", Node::NodeType::TERMINAL)
		.value("MAP", Node::NodeType::MAP)
		.value("AGGR", Node::NodeType::AGGR)
		.value("NONE", Node::NodeType::NONE)
	;

	py::enum_<Node::AmlType>(m, "AmlType")
		.value("NONE", Node::AmlType::NONE)
		.value("NULL_NODE", Node::AmlType::NULL_NODE)
		.value("TYPE", Node::AmlType::TYPE)
		.value("TERMINAL", Node::AmlType::TERMINAL)
		.value("BLOCK", Node::AmlType::BLOCK)
		.value("BLOCK_INTERN", Node::AmlType::BLOCK_INTERN)
		.value("ENUMERATION", Node::AmlType::ENUMERATION)
		.value("ENUMERATOR", Node::AmlType::ENUMERATOR)
		.value("ENUMERATORS", Node::AmlType::ENUMERATORS)
		.value("MEMBER", Node::AmlType::MEMBER)
		.value("MEMBERS", Node::AmlType::MEMBERS)
		.value("PDT", Node::AmlType::PDT)
		.value("REFERRER", Node::AmlType::REFERRER)
		.value("ROOT", Node::AmlType::ROOT)
		.value("STRUCT", Node::AmlType::STRUCT)
		.value("STRUCT_MEMBER", Node::AmlType::STRUCT_MEMBER)
		.value("TAGGED_STRUCT", Node::AmlType::TAGGED_STRUCT)
		.value("TAGGED_STRUCT_DEFINITION", Node::AmlType::TAGGED_STRUCT_DEFINITION)
		.value("TAGGED_STRUCT_MEMBER", Node::AmlType::TAGGED_STRUCT_MEMBER)
		.value("TAGGED_UNION", Node::AmlType::TAGGED_UNION)
		.value("TAGGED_UNION_MEMBER", Node::AmlType::TAGGED_UNION_MEMBER)
	;

	py::enum_<AMLPredefinedTypeEnum>(m, "AMLPredefinedTypeEnum")
		.value("CHAR", AMLPredefinedTypeEnum::CHAR)
		.value("INT", AMLPredefinedTypeEnum::INT)
		.value("LONG", AMLPredefinedTypeEnum::LONG)
		.value("UCHAR", AMLPredefinedTypeEnum::UCHAR)
		.value("UINT", AMLPredefinedTypeEnum::UINT)
		.value("ULONG", AMLPredefinedTypeEnum::ULONG)
		.value("INT64", AMLPredefinedTypeEnum::INT64)
		.value("UINT64", AMLPredefinedTypeEnum::UINT64)
		.value("DOUBLE", AMLPredefinedTypeEnum::DOUBLE)
		.value("FLOAT", AMLPredefinedTypeEnum::FLOAT)
		.value("FLOAT16", AMLPredefinedTypeEnum::FLOAT16)
	;
}
