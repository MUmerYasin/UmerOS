# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""UmerOS /examples - Example scripts and demos.  [EXPERIMENTAL]

Reference starter that satisfies the UmerOS per-file baseline: canonical
GPL-3.0 header, module docstring with tier label, ``from __future__ import
annotations`` and logging.  Examples are reference corpus, not reachable from
the boot path -- see docs/reference_corpus.md.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

import logging

__version__ = "1.0.0"
__all__: list[str] = []

log = logging.getLogger("UmerOS.Examples")
