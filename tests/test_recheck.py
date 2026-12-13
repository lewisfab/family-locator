"""Waking a parked phone's Home Assistant app: a silent command that the app on that phone understands."""

from __future__ import annotations

import time

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component

from custom_components.family_locator.const import DOMAIN, RECHECK_SECONDS


async def _setup(hass: HomeAssistant):
    assert await async_setup_component(hass, "http", {})
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    fl = hass.data[DOMAIN]
    await hass.async_add_executor_job(fl.db.delete_member, "sam")
    await fl.async_add_member("Sam")
    fl.members["sam"]["person"] = "person.sam"
    return fl


def _phone(hass: HomeAssistant, slug: str, os_name: str | None, manufacturer: str, model: str) -> None:
    """A Home Assistant app on a phone, linked to person.sam."""
    app = MockConfigEntry(domain="mobile_app", data={"os_name": os_name} if os_name else {})
    app.add_to_hass(hass)
    dev = dr.async_get(hass).async_get_or_create(
        config_entry_id=app.entry_id, identifiers={("mobile_app", slug)}, manufacturer=manufacturer, model=model, name=slug
    )
    er.async_get(hass).async_get_or_create(
        "device_tracker", "mobile_app", slug, suggested_object_id=slug, device_id=dev.id, config_entry=app
    )
    hass.states.async_set("person.sam", "home", {"device_trackers": [f"device_tracker.{slug}"]})


@pytest.mark.parametrize(
    ("os_name", "manufacturer", "model", "ios"),
    [
        ("iOS", "Apple", "iPhone15,2", True),
        ("iPadOS", "Apple", "iPad13,1", True),
        (None, "Apple", "iPhone15,2", True),  # older registrations without os_name
        ("Android", "Google", "Pixel 8", False),
        (None, "samsung", "SM-S918B", False),
    ],
)
async def test_knows_which_phones_are_iphones(hass, os_name, manufacturer, model, ios):
    fl = await _setup(hass)
    _phone(hass, "sams_phone", os_name, manufacturer, model)
    assert fl._companion_is_ios(fl.members["sam"]) is ios


@pytest.mark.parametrize(("ios", "message"), [(True, "request_location_update"), (False, "command_update_sensors")])
async def test_parked_phone_gets_a_command_its_app_understands(hass, ios, message):
    fl = await _setup(hass)
    sent = []
    hass.services.async_register("notify", "mobile_app_sams_phone", lambda call: sent.append(call.data["message"]))
    now = time.time()
    fl._started = now - 3600
    fl.last["sam"] = {"tst": now - RECHECK_SECONDS - 60, "lat": 41.4, "lon": -82.2}
    fl._companion = lambda m: ("mobile_app_sams_phone", None, None, None)
    fl._companion_is_ios = lambda m: ios
    fl._maybe_recheck("sam", fl.members["sam"], now)
    await hass.async_block_till_done()
    assert sent == [message]
