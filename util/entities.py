"""Find matching entities in config files."""

import sys

from custom_components.green_electric.helpers.device_config import (
    GreenElectricDeviceConfig,
    available_configs,
)


def main() -> int:
    for config in available_configs():
        device = GreenElectricDeviceConfig(config)
        for entity in device.all_entities():
            if entity.config_id == sys.argv[1]:
                print(f"{config}:{entity._config.__line__}: found {entity.config_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
