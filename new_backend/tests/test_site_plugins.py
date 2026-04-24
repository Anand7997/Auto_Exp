from execution.plugins import get_plugin, resolve_site_plugin


def test_resolve_site_plugin_defaults_to_base_for_non_mapped_project():
    assert resolve_site_plugin(project_name="Acme Portal") == "base"


def test_resolve_site_plugin_stays_generic_for_ixigo_named_projects_without_override():
    assert resolve_site_plugin(project_name="Ixigo Flights") == "base"


def test_explicit_site_plugin_override_wins():
    assert resolve_site_plugin(project_name="Acme Portal", explicit_site_plugin="ixigo") == "ixigo"


def test_ixigo_plugin_exposes_legacy_actions_and_site_handlers():
    plugin = get_plugin("ixigo")

    assert "CLICK_BUS_QUICK_DATE" in plugin.get_legacy_select_actions()
    assert "city_input" in plugin.get_action_handlers()
    assert "legacy_click_and_select" in plugin.get_action_handlers()
