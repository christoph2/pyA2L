#!/usr/bin/env python

__copyright__ = """
    pySART - Simplified AUTOSAR-Toolkit for Python.

   (C) 2009-2019 by Christoph Schueler <github.com/Christoph2,
                                        cpu12.gems@googlemail.com>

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
"""

__author__ = "Christoph Schueler"
__version__ = "0.9"

##
## Convenience functions for Mako Templates.
##

from io import StringIO

from mako import exceptions
from mako.runtime import Context
from mako.template import Template

# from csstuff import strings


def indentText(text: str, leftmargin: int = 0):
    lines = text.splitlines()
    if leftmargin == 0:
        return "\n".join(lines)
    prefix = " " * leftmargin
    return "\n".join(f"{prefix}{line}" if line else "" for line in lines)


# TODO: rename to 'renderTemplate'!


def doTemplate(
    tmpl,
    namespace=None,
    leftMargin=0,
    rightMargin=80,
    formatExceptions=True,
    encoding="utf-8",
):
    if namespace is None:
        namespace = {}
    buf = StringIO()
    ctx = Context(buf, **namespace)
    try:
        tobj = Template(
            filename=tmpl, output_encoding=encoding, format_exceptions=formatExceptions
        )  # nosec B702 — Mako generates ASAP2/A2L plain-text protocol files, not HTML; XSS is not applicable
        tobj.render_context(ctx)
    except Exception:  # noqa: BLE001 - template errors are rendered, not propagated
        print(exceptions.text_error_template().render())
        return None
    # return strings.reformat(buf.getvalue(), leftMargin, rightMargin)
    return buf.getvalue()


def doTemplateFromText(
    tmpl,
    namespace=None,
    leftMargin=0,
    rightMargin=80,
    formatExceptions=True,
    encoding="utf-8",
):
    if namespace is None:
        namespace = {}
    buf = StringIO()
    ctx = Context(buf, **namespace)
    try:
        tobj = Template(
            text=tmpl, output_encoding=encoding, format_exceptions=formatExceptions
        )  # nosec B702 — generates A2L plain-text, not HTML
        tobj.render_context(ctx)
    except Exception:  # noqa: BLE001 - template errors are rendered, not propagated
        print(exceptions.text_error_template().render())
        return None
    return indentText(buf.getvalue(), leftMargin)  # , rightMargin)


def callDef(template, definition, *args, **kwargs):
    return template.get_def(definition).render(*args, **kwargs)
