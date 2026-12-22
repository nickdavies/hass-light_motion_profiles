from typing import Mapping, Any

from homeassistant.const import STATE_ON

from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.components.group.switch import SwitchGroup
from homeassistant.components.switch import SwitchEntity, DOMAIN as SWITCH_DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.entity_platform import AddEntitiesCallback


from .datatypes import Config, User, Entity


async def async_setup_platform(
    hass: HomeAssistant,
    raw_config: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
    config: Config,
) -> None:
    user_switches = []
    for user in config.users_groups.users.values():
        if user.guest:
            user_switches.append(GuestExistsSwitch(user))

    async_add_entities(user_switches)

    ks_settings = config.settings.killswitch

    killswitches = []
    killswitches.append(
        KillSwitch(config.global_killswitch_entity, icon=ks_settings.global_icon)
    )

    killswitch_icon = ks_settings.default_icon
    for light_config in config.lights.values():
        killswitches.append(
            KillSwitch(
                light_config.killswitch_entity, icon=killswitch_icon, unique=True
            )
        )

    async_add_entities(killswitches)

    async_add_entities(
        AreaKillSwitch(
            config.area_killswitch_entity(area),
            [light.killswitch_entity for light in lights],
            icon=killswitch_icon,
        )
        for area, lights in config.lights_by_area().items()
    )


class _BasicSwitch(SwitchEntity):
    def turn_on(self, **kwargs: Mapping[Any, Any]) -> None:
        self._attr_is_on = True

    def turn_off(self, **kwargs: Mapping[Any, Any]) -> None:
        self._attr_is_on = False


class GuestExistsSwitch(_BasicSwitch, RestoreEntity):
    def __init__(self, user: User) -> None:
        entity = user.exists_entity
        assert entity.domain.value == SWITCH_DOMAIN
        self._attr_name = entity.name
        self._attr_icon = user.exists_icon

    async def async_added_to_hass(self) -> None:
        """Run when entity about to be added."""
        await super().async_added_to_hass()
        if not (last_state := await self.async_get_last_state()):
            return
        self._attr_is_on = last_state.state == STATE_ON


class KillSwitch(_BasicSwitch, RestoreEntity):
    def __init__(self, entity: Entity, icon: str | None, unique: bool = False) -> None:
        assert entity.domain.value == SWITCH_DOMAIN
        self._attr_name = entity.name
        self._attr_icon = icon
        # Off until set, not unknown: a tap on an unknown switch turns it off.
        self._attr_is_on = False
        if unique:
            self._attr_unique_id = entity.name

    async def async_added_to_hass(self) -> None:
        """Run when entity about to be added."""
        await super().async_added_to_hass()
        if not (last_state := await self.async_get_last_state()):
            return
        self._attr_is_on = last_state.state == STATE_ON


class AreaKillSwitch(SwitchGroup):
    """Every killswitch in an area as one switch: on only while all of them
    are, so turning it on from a mix freezes the rest."""

    def __init__(
        self, entity: Entity, killswitches: list[Entity], icon: str | None
    ) -> None:
        assert entity.domain.value == SWITCH_DOMAIN
        super().__init__(
            unique_id=entity.name,
            name=entity.name,
            entity_ids=[killswitch.full for killswitch in killswitches],
            mode=True,
        )
        self._attr_icon = icon
