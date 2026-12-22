"""The Debug details dashboard and the fragments, built with lovelace_codegen.

Every other test leaves `debug_dashboard` unset, so this is what shows that the
dashboard still registers and renders against the installed lovelace_codegen.
"""

import copy
from types import SimpleNamespace
from typing import Any

import pytest
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import area_registry as ar
from homeassistant.loader import DATA_CUSTOM_COMPONENTS
from homeassistant.setup import async_setup_component

from .conftest import (
    BEDSIDE_AUTOMATION,
    EVERYONE_ANY_AWAKE,
    BEDSIDE_LIGHT,
    BEDSIDE_MOTION,
    DOMAIN,
    GROUP_PRESENCE,
    PERSON_USER_A,
    SIMPLE_ROOM_AUTOMATION,
    SIMPLE_ROOM_KS,
    SIMPLE_ROOM_LIGHT,
    SIMPLE_ROOM_MOTION,
    TEST_CONFIG,
    USER_A_PRESENCE,
    USER_B_PRESENCE,
    _ensure_custom_components_path,
)


BEDSIDE_KS = "switch.killswitch_motion_bedside_lamp"
SIMPLE_ROOM_BULBS = ("light.simple_room_a", "light.simple_room_b")


def _entity_ids(node: Any) -> list[str]:
    """Every entity id anywhere in a rendered card tree."""
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "entity" and isinstance(value, str):
                found.append(value)
            else:
                found.extend(_entity_ids(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_entity_ids(item))
    return found


async def _setup_dashboards(
    hass: HomeAssistant,
    areas: dict[str, str] | None = None,
    floorplans: dict[str, Any] | None = None,
) -> HomeAssistant:
    """Set the component up with the debug dashboards on, `areas` (light config
    name to area id) as the light configs' `area:` keys, and `floorplans` as the
    dashboard's."""
    config = copy.deepcopy(TEST_CONFIG)
    config[DOMAIN]["settings"]["debug_dashboard"] = (
        {"floorplans": floorplans} if floorplans is not None else {}
    )
    for light, area in (areas or {}).items():
        config[DOMAIN]["light_configs"][light]["area"] = area

    # The entities the config names but other integrations own. simple_room's
    # light is a Zigbee2MQTT group of two bulbs; bedside_lamp's is one bulb.
    for entity_id in (PERSON_USER_A, SIMPLE_ROOM_MOTION, BEDSIDE_MOTION):
        hass.states.async_set(entity_id, "on")
    for entity_id in (SIMPLE_ROOM_LIGHT, BEDSIDE_LIGHT, *SIMPLE_ROOM_BULBS):
        hass.states.async_set(entity_id, "off")

    hass.data.pop(DATA_CUSTOM_COMPONENTS, None)
    _ensure_custom_components_path()

    assert await async_setup_component(hass, DOMAIN, config), "setup failed"
    await hass.async_block_till_done()
    # After setup, whose light calls leave a mock light's state bare.
    hass.states.async_set(
        SIMPLE_ROOM_LIGHT, "off", {"group_entities": list(SIMPLE_ROOM_BULBS)}
    )
    return hass


@pytest.fixture
async def with_dashboards(
    hass: HomeAssistant, light_service_calls: list[ServiceCall]
) -> HomeAssistant:
    return await _setup_dashboards(hass)


async def test_the_dashboard_registers_and_renders(
    with_dashboards: HomeAssistant,
) -> None:
    dashboard = with_dashboards.data["lovelace"].dashboards["debug-details"]
    config = await dashboard.async_load(False)

    assert config["views"], "rendered no views"
    assert _entity_ids(config), "rendered no entities"


async def test_every_entity_on_the_dashboards_exists(
    with_dashboards: HomeAssistant,
) -> None:
    """A card naming an entity the component never created renders as a blank
    row nobody notices."""
    missing = set()
    dashboard = with_dashboards.data["lovelace"].dashboards["debug-details"]
    for entity_id in _entity_ids(await dashboard.async_load(False)):
        if with_dashboards.states.get(entity_id) is None:
            missing.add(entity_id)

    assert not missing


# --- Fragments ---
#
# Registered whether or not Debug details is on, so these use the plain
# `integration` fixture. Debug details is built from the same functions, so
# each fragment it uses should appear on it card for card.


def _registry(hass: HomeAssistant) -> Any:
    from custom_components.lovelace_codegen.fragments import DATA_FRAGMENTS

    return hass.data[DATA_FRAGMENTS]


def _render(hass: HomeAssistant, name: str, **params: str) -> Any:
    return _registry(hass).get(DOMAIN, name).render(params)


def _all_fragment_renders(hass: HomeAssistant) -> list[Any]:
    lights = TEST_CONFIG[DOMAIN]["light_configs"]
    users = TEST_CONFIG[DOMAIN]["users"]
    return [
        _render(hass, "users_groups"),
        _render(hass, "presence_outputs"),
        _render(hass, "killswitches"),
        _render(hass, "light_automation_states"),
        _render(hass, "motion_inputs"),
        *(_render(hass, "user", user=user) for user in users),
        *(_render(hass, "light_config", light=light) for light in lights),
        *(_render(hass, "manual_lights", light=light) for light in lights),
        *(_render(hass, "group", group=g) for g in TEST_CONFIG[DOMAIN]["groups"]),
    ]


async def test_fragments_are_registered_without_the_dashboards(
    integration: HomeAssistant,
) -> None:
    assert _registry(integration).names(DOMAIN) == [
        "group",
        "killswitches",
        "light_automation_states",
        "light_config",
        "manual_lights",
        "motion_inputs",
        "presence_outputs",
        "user",
        "users_groups",
    ]


async def test_the_fragments_into_debug_details_come_with_it(
    with_dashboards: HomeAssistant,
) -> None:
    """rooms, people and groups link to its pages, so they would lead nowhere
    without it."""
    assert {"groups", "people", "rooms"} <= set(
        _registry(with_dashboards).names(DOMAIN)
    )


async def test_every_entity_in_every_fragment_exists(
    integration: HomeAssistant,
) -> None:
    missing = {
        entity_id
        for card in _all_fragment_renders(integration)
        for entity_id in _entity_ids(card)
        if integration.states.get(entity_id) is None
    }
    assert not missing


@pytest.mark.parametrize(
    ("name", "params"),
    [
        ("user", {"user": "nobody"}),
        ("user", {}),
        ("light_config", {"light": "attic"}),
        ("manual_lights", {"light": "attic"}),
        ("group", {"group": "nobody"}),
        ("killswitches", {"light": "simple_room"}),
    ],
)
async def test_fragments_reject_bad_params(
    integration: HomeAssistant, name: str, params: dict[str, str]
) -> None:
    import voluptuous as vol

    with pytest.raises(vol.Invalid):
        _render(integration, name, **params)


async def test_a_fragment_over_the_websocket(
    integration: HomeAssistant, hass_ws_client: Any
) -> None:
    client = await hass_ws_client(integration)
    await client.send_json_auto_id(
        {
            "type": "lovelace_codegen/fragment",
            "source": DOMAIN,
            "name": "light_config",
            "params": {"light": "bedside_lamp"},
        }
    )
    msg = await client.receive_json()

    assert msg["success"], msg
    assert msg["result"]["title"] == "bedside_lamp"
    assert BEDSIDE_LIGHT in _entity_ids(msg["result"])


async def test_group_lists_its_members_in_user_order(
    integration: HomeAssistant,
) -> None:
    card = _render(integration, "group", group="everyone")

    assert card["title"] == "Everyone"
    assert _entity_ids(card) == [GROUP_PRESENCE, USER_A_PRESENCE, USER_B_PRESENCE]


async def test_manual_lights_lists_a_zigbee2mqtt_groups_bulbs(
    integration: HomeAssistant,
) -> None:
    """Without the group itself: it is the light config card's Light."""
    integration.states.async_set(
        SIMPLE_ROOM_LIGHT, "on", {"group_entities": list(SIMPLE_ROOM_BULBS)}
    )

    card = _render(integration, "manual_lights", light="simple_room")

    assert _entity_ids(card) == list(SIMPLE_ROOM_BULBS)


async def test_manual_lights_lists_a_light_groups_bulbs(
    integration: HomeAssistant,
) -> None:
    """Home Assistant's own light groups name their members in `entity_id`."""
    integration.states.async_set(
        SIMPLE_ROOM_LIGHT, "on", {"entity_id": list(SIMPLE_ROOM_BULBS)}
    )

    card = _render(integration, "manual_lights", light="simple_room")

    assert _entity_ids(card) == list(SIMPLE_ROOM_BULBS)


async def test_manual_lights_on_a_single_light(integration: HomeAssistant) -> None:
    assert _entity_ids(_render(integration, "manual_lights", light="bedside_lamp")) == [
        BEDSIDE_LIGHT
    ]


async def test_manual_lights_says_lights_once(integration: HomeAssistant) -> None:
    from custom_components.light_motion_profiles.dashboards import (
        manual_lights_card,
    )

    light: Any = SimpleNamespace(lights=SimpleNamespace(entity=BEDSIDE_LIGHT))

    assert manual_lights_card(integration, "bedside_lamp", light).title == (
        "Bedside lamp lights"
    )
    assert manual_lights_card(integration, "dining_lights", light).title == (
        "Dining lights"
    )


# --- Debug details, the pages behind hass-configs' Debug dashboard ---


async def _debug(hass: HomeAssistant) -> dict[str, Any]:
    dashboard = hass.data["lovelace"].dashboards["debug-details"]
    return await dashboard.async_load(False)


async def _views(hass: HomeAssistant) -> dict[str, Any]:
    return {v["path"]: v for v in (await _debug(hass))["views"]}


def _cards(view: dict[str, Any]) -> list[Any]:
    return view["cards"][0]["cards"]


@pytest.fixture
async def with_rooms(
    hass: HomeAssistant, light_service_calls: list[ServiceCall]
) -> HomeAssistant:
    """simple_room is in "Living"; bedside_lamp in "Bedroom", which has no icon."""
    areas = ar.async_get(hass)
    living = areas.async_create("Living", icon="mdi:sofa")
    bedroom = areas.async_create("Bedroom")
    return await _setup_dashboards(
        hass, {"simple_room": living.id, "bedside_lamp": bedroom.id}
    )


async def test_debug_details_is_off_the_sidebar(
    with_dashboards: HomeAssistant,
) -> None:
    """hass-configs' Debug dashboard is the way in; this is what it links to."""
    dashboard = with_dashboards.data["lovelace"].dashboards["debug-details"]

    assert dashboard.config["show_in_sidebar"] is False
    assert dashboard.config["title"] == "Debug details"


async def test_debug_details_opens_on_the_rooms(with_rooms: HomeAssistant) -> None:
    main = (await _debug(with_rooms))["views"][0]

    assert main["path"] == "main"
    assert main["cards"] == [_render(with_rooms, "rooms")]
    assert [g["title"] for g in _cards(main)] == ["Rooms"]


async def test_people_is_people_then_groups_then_presence_outputs(
    with_rooms: HomeAssistant,
) -> None:
    people = (await _views(with_rooms))["people"]
    grids = _cards(people)

    assert people["subview"] is True
    assert grids == [
        _render(with_rooms, "people"),
        _render(with_rooms, "groups"),
        _render(with_rooms, "presence_outputs"),
    ]
    assert [g["title"] for g in grids] == ["People", "Groups", "Presence outputs"]
    assert [t["entity"] for t in grids[0]["cards"]] == [
        USER_A_PRESENCE,
        USER_B_PRESENCE,
    ]
    assert [t["entity"] for t in grids[1]["cards"]] == [GROUP_PRESENCE]
    assert EVERYONE_ANY_AWAKE in _entity_ids(grids[2])
    assert [t["tap_action"]["navigation_path"] for t in grids[0]["cards"]] == [
        "/debug-details/user-user_a",
        "/debug-details/user-user_b",
    ]


async def test_killswitches_is_just_the_killswitches(
    with_rooms: HomeAssistant,
) -> None:
    killswitches = (await _views(with_rooms))["killswitches"]

    assert killswitches["subview"] is True
    assert _cards(killswitches) == [_render(with_rooms, "killswitches")]


async def test_rooms_come_from_areas_sorted_by_name(with_rooms: HomeAssistant) -> None:
    rooms = _cards((await _debug(with_rooms))["views"][0])[0]["cards"]

    assert [(r["type"], r["name"], r["icon"]) for r in rooms] == [
        ("button", "Bedroom", "mdi:texture-box"),
        ("button", "Living", "mdi:sofa"),
    ]
    assert [r["tap_action"]["navigation_path"] for r in rooms] == [
        "/debug-details/room-bedroom",
        "/debug-details/room-living",
    ]


async def test_a_config_with_no_area_is_unassigned(
    with_dashboards: HomeAssistant,
) -> None:
    rooms = _cards((await _debug(with_dashboards))["views"][0])[0]["cards"]

    assert [r["name"] for r in rooms] == ["Unassigned"]
    room = _cards((await _views(with_dashboards))["room-unassigned"])
    assert [card["title"] for card in room] == [
        "simple_room",
        "Simple room lights",
        "bedside_lamp",
    ]


async def test_an_area_that_doesnt_exist_still_gets_a_room(
    hass: HomeAssistant, light_service_calls: list[ServiceCall]
) -> None:
    await _setup_dashboards(hass, {"simple_room": "attic"})

    rooms = _cards((await _debug(hass))["views"][0])[0]["cards"]

    assert [(r["name"], r["icon"]) for r in rooms] == [
        ("Attic", "mdi:alert-circle-outline"),
        ("Unassigned", "mdi:help-box-outline"),
    ]


@pytest.fixture
async def with_shared_room(
    hass: HomeAssistant, light_service_calls: list[ServiceCall]
) -> HomeAssistant:
    """Both light configs in "Living"."""
    living = ar.async_get(hass).async_create("Living", icon="mdi:sofa")
    return await _setup_dashboards(
        hass, {"simple_room": living.id, "bedside_lamp": living.id}
    )


async def test_a_room_is_each_configs_cards_one_after_another(
    with_shared_room: HomeAssistant,
) -> None:
    """After the controls for the whole room."""
    views = await _views(with_shared_room)
    hass = with_shared_room
    rooms = _cards(views["main"])[0]["cards"]

    assert rooms[0]["tap_action"]["navigation_path"] == "/debug-details/room-living"
    assert views["room-living"]["title"] == "Living"
    assert _cards(views["room-living"]) == [
        _render(hass, "room_controls", area="living"),
        _render(hass, "light_config", light="simple_room"),
        _render(hass, "manual_lights", light="simple_room"),
        # bedside_lamp's light is one bulb, its light config card's Light.
        _render(hass, "light_config", light="bedside_lamp"),
    ]
    assert not [path for path in views if path.startswith("light-")]


async def test_a_room_with_one_config_is_a_room_too(
    with_rooms: HomeAssistant,
) -> None:
    views = await _views(with_rooms)

    assert views["room-living"]["title"] == "Living"
    assert not [path for path in views if path.startswith("light-")]


def _navigation(tap_action: dict[str, Any] | list[dict[str, Any]]) -> str | None:
    """Where a tap goes, if it navigates. floorplan_tap makes a floor plan's tap a
    list, its `navigate` then a `fire-dom-event`; earlier lovelace_codegen
    wrapped it for Home Assistant's action handler, as `codegen_action`."""
    for action in tap_action if isinstance(tap_action, list) else [tap_action]:
        action = action.get("codegen_action", action)
        if action.get("action") == "navigate":
            return action["navigation_path"]
    return None


def _links(view: dict[str, Any]) -> list[str]:
    """Every navigation from a view's grids and floor plans."""
    found = []
    for card in _cards(view):
        children = card.get("cards", card.get("config", {}).get("rules", []))
        found += [
            path
            for child in children
            if (path := _navigation(child.get("tap_action", {}))) is not None
        ]
    return found


# Linked to from hass-configs' Debug dashboard rather than from here.
LINKED_FROM_OUTSIDE = {"people", "killswitches"}


async def _assert_links_lead_to_subviews_that_lead_back(hass: HomeAssistant) -> None:
    """Every page is linked to, and goes back the way it came: these are linked
    from other dashboards too, so no fixed back path would be right."""
    views = await _views(hass)
    links = [link for view in views.values() for link in _links(view)]
    subviews = {f"/debug-details/{path}" for path in views if path != "main"}

    assert set(links) | {f"/debug-details/{p}" for p in LINKED_FROM_OUTSIDE} == (
        subviews
    )
    for path, view in views.items():
        if path == "main":
            continue
        assert view["subview"] is True
        assert "back_path" not in view, f"{path} has a fixed way back"


async def test_every_link_leads_to_a_subview_that_leads_back(
    with_rooms: HomeAssistant,
) -> None:
    await _assert_links_lead_to_subviews_that_lead_back(with_rooms)


async def test_every_link_in_a_shared_room_leads_back(
    with_shared_room: HomeAssistant,
) -> None:
    await _assert_links_lead_to_subviews_that_lead_back(with_shared_room)


async def test_the_subviews_are_made_of_the_fragments(
    with_rooms: HomeAssistant,
) -> None:
    views = await _views(with_rooms)
    hass = with_rooms

    assert _cards(views["user-user_a"]) == [_render(hass, "user", user="user_a")]
    assert _cards(views["group-everyone"]) == [
        _render(hass, "group", group="everyone"),
        _render(hass, "user", user="user_a"),
        _render(hass, "user", user="user_b"),
    ]
    assert _cards(views["room-living"]) == [
        _render(hass, "room_controls", area="living"),
        _render(hass, "light_config", light="simple_room"),
        _render(hass, "manual_lights", light="simple_room"),
    ]


# --- The controls for a whole room ---

LIVING_KS = "switch.killswitch_area_living"


async def test_a_room_with_no_light_of_its_own_has_only_the_killswitch(
    with_rooms: HomeAssistant,
) -> None:
    controls = _render(with_rooms, "room_controls", area="living")

    assert _entity_ids(controls) == [LIVING_KS]


async def test_a_rooms_light_is_beside_its_killswitch(
    with_plan: HomeAssistant,
) -> None:
    controls = _cards((await _views(with_plan))["room-living"])[0]

    assert controls["type"] == "horizontal-stack"
    assert [(c["type"], c["entity"]) for c in controls["cards"]] == [
        ("light", LIVING_LIGHT),
        ("button", LIVING_KS),
    ]


async def _switch(hass: HomeAssistant, service: str, entity_id: str) -> None:
    await hass.services.async_call(
        "switch", service, {"entity_id": entity_id}, blocking=True
    )
    await hass.async_block_till_done()


async def test_an_areas_killswitch_is_all_of_its_configs_killswitches(
    with_shared_room: HomeAssistant,
) -> None:
    hass = with_shared_room

    def states() -> list[str]:
        return [
            hass.states.get(e).state for e in (LIVING_KS, SIMPLE_ROOM_KS, BEDSIDE_KS)
        ]

    # Never set is off, so the first tap on the dashboard freezes the room.
    assert states() == ["off", "off", "off"]
    await _switch(hass, "turn_on", LIVING_KS)
    assert states() == ["on", "on", "on"]

    # One released: the room isn't frozen, and a tap freezes it again.
    await _switch(hass, "turn_off", BEDSIDE_KS)
    assert states() == ["off", "on", "off"]
    await _switch(hass, "toggle", LIVING_KS)
    assert states() == ["on", "on", "on"]

    await _switch(hass, "toggle", LIVING_KS)
    assert states() == ["off", "off", "off"]


async def test_an_areas_killswitch_leaves_other_areas_alone(
    with_rooms: HomeAssistant,
) -> None:
    await _switch(with_rooms, "turn_on", LIVING_KS)

    assert with_rooms.states.get(SIMPLE_ROOM_KS).state == "on"
    assert with_rooms.states.get(BEDSIDE_KS).state == "off"


# --- Rooms on a floor plan ---

LIVING_LIGHT = "light.living_all"

# Living and a pantry are on the plan; the bedroom isn't on it.
PLAN_AREAS = {
    "image": "/local/floorplan/ground.svg",
    "areas": {
        "living": {"room": "living", "light": LIVING_LIGHT},
        "pantry": {"room": "pantry"},
    },
}


@pytest.fixture
async def with_plan(
    hass: HomeAssistant, light_service_calls: list[ServiceCall]
) -> HomeAssistant:
    """with_rooms, with a pantry area that has no light configs, and the areas
    above as the plan "ground"."""
    areas = ar.async_get(hass)
    living = areas.async_create("Living", icon="mdi:sofa")
    bedroom = areas.async_create("Bedroom")
    areas.async_create("Pantry")
    assert living.id == "living"
    return await _setup_dashboards(
        hass,
        {"simple_room": living.id, "bedside_lamp": bedroom.id},
        floorplans={"ground": PLAN_AREAS},
    )


async def test_rooms_on_the_plan_are_on_it_and_the_rest_below(
    with_plan: HomeAssistant,
) -> None:
    plan, others = _cards((await _debug(with_plan))["views"][0])[:2]

    assert plan["type"] == "custom:floorplan-card"
    assert plan["title"] == "Rooms"
    assert plan["config"]["image"]["location"] == "/local/floorplan/ground.svg"
    assert others["title"] == "Other rooms"
    assert [r["name"] for r in others["cards"]] == ["Bedroom"]


async def test_a_room_on_the_plan_opens_from_its_area(
    with_plan: HomeAssistant,
) -> None:
    from custom_components.lovelace_codegen import floorplan_tap, navigate

    plan = _cards((await _debug(with_plan))["views"][0])[0]

    [_, tap] = plan["config"]["rules"]
    assert tap == floorplan_tap("area-living", navigate("/debug-details/room-living"))
    assert _navigation(tap["tap_action"]) == "/debug-details/room-living"


async def test_a_room_on_the_plan_shows_its_lights_and_profiles(
    hass: HomeAssistant, light_service_calls: list[ServiceCall]
) -> None:
    """Both configs in Living: the area is coloured by both lights, and its
    text is both profiles, as ha-floorplan templates over their states."""
    ar.async_get(hass).async_create("Living")
    await _setup_dashboards(
        hass,
        {"simple_room": "living", "bedside_lamp": "living"},
        floorplans={"ground": PLAN_AREAS},
    )
    plan = _cards((await _debug(hass))["views"][0])[0]

    [state, _] = plan["config"]["rules"]
    assert state["entities"] == [
        SIMPLE_ROOM_LIGHT,
        BEDSIDE_LIGHT,
        SIMPLE_ROOM_AUTOMATION,
        BEDSIDE_AUTOMATION,
    ]
    fill, text = state["state_action"]
    assert fill["service"] == "floorplan.style_set"
    assert fill["service_data"] == {
        "elements": ["area-living"],
        "style": f"${{functions.fill([entities['{SIMPLE_ROOM_LIGHT}'], "
        f"entities['{BEDSIDE_LIGHT}']])}}",
    }
    assert text["service"] == "floorplan.text_set"
    assert text["service_data"] == {
        "element": "area-living-value",
        "text": f"${{functions.profiles([entities['{SIMPLE_ROOM_AUTOMATION}'], "
        f"entities['{BEDSIDE_AUTOMATION}']])}}",
    }
    assert plan["config"]["functions"].startswith(">")
    assert "fill:" in plan["config"]["functions"]
    assert "profiles:" in plan["config"]["functions"]
    # ha-floorplan's sandbox parses ES2019 and can't spread a Set; any of these
    # fails every template on the plan.
    for unsupported in ("??", "?.", "new Set"):
        assert unsupported not in plan["config"]["functions"]


async def test_an_area_on_the_plan_with_no_lights_is_greyed(
    with_plan: HomeAssistant,
) -> None:
    plan = _cards((await _debug(with_plan))["views"][0])[0]

    [grey] = plan["config"]["startup_action"]
    assert grey["service"] == "floorplan.style_set"
    assert grey["service_data"]["elements"] == ["area-pantry"]
    assert grey["service_data"]["style"].startswith("--area-fill:")


async def test_every_link_on_the_plan_leads_back(with_plan: HomeAssistant) -> None:
    await _assert_links_lead_to_subviews_that_lead_back(with_plan)


async def test_a_plan_that_isnt_an_area_list_fails_setup(
    hass: HomeAssistant, light_service_calls: list[ServiceCall]
) -> None:
    """The area list is config, so a bad one is a config error, not a plan
    quietly left off the dashboard."""
    config = copy.deepcopy(TEST_CONFIG)
    config[DOMAIN]["settings"]["debug_dashboard"] = {
        "floorplans": {"ground": {"areas": ["living"]}}
    }
    hass.data.pop(DATA_CUSTOM_COMPONENTS, None)
    _ensure_custom_components_path()

    assert not await async_setup_component(hass, DOMAIN, config)
