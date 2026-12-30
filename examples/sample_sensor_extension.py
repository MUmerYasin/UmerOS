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

"""Sample Kernel Extension: Virtual Sensor Driver.  [EXPERIMENTAL]

Demonstrates the type-safe Kernel Extension DSL with declared capabilities
and Result/Option return types.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""

from __future__ import annotations

from sdk.kernel_dsl.extension_base import KernelExtension, system_capability
from sdk.kernel_dsl.types import Result, Success, Failure, Option, Some, None_


class VirtualSensorExtension(KernelExtension):
    """Simulated virtual sensor kernel extension."""

    def __init__(self) -> None:
        """Initialise the extension with sensor.read / sensor.write caps."""
        super().__init__("virtual_sensor", capabilities={"sensor.read", "sensor.write"})

    @system_capability("sensor.read")
    def read_temperature(self) -> Result[float, str]:
        """Read temperature from the virtual sensor."""
        return Success(23.5)

    @system_capability("sensor.read")
    def read_humidity(self) -> Result[float, str]:
        """Read humidity from the virtual sensor."""
        return Success(45.2)

    @system_capability("sensor.write")
    def calibrate(self, offset: float) -> Result[bool, str]:
        """Calibrate sensor with an offset in [-10, 10]."""
        if offset < -10 or offset > 10:
            return Failure("Offset out of range [-10, 10]")
        return Success(True)

    def get_status(self) -> Option[str]:
        """Get sensor status."""
        return Some("operational")
