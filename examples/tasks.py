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

"""UmerOS /examples cooperative demo tasks.  [EXPERIMENTAL]

Reference starter showing cooperative async tasks for the hybrid scheduler,
using ``logging`` instead of ``print`` and Google-style docstrings.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

import asyncio
import logging

log = logging.getLogger("UmerOS.Examples.Tasks")


async def simple_io_task() -> None:
    """Simulate cooperative blocking I/O broken into short awaits.

    Yields control to the event loop between steps so the hybrid scheduler
    can interleave other tasks.
    """
    for i in range(3):
        log.info("[task] simple_io_task step %d", i)
        await asyncio.sleep(0.02)


async def long_compute_task() -> None:
    """Simulate CPU-bound work broken into cooperative yields.

    Accumulates a sum while periodically yielding control so the event loop
    remains responsive.
    """
    total = 0
    for i in range(100000):
        total += i
        if i % 10000 == 0:
            await asyncio.sleep(0)  # yield control
    log.info("[task] long_compute_task done %d", total)
