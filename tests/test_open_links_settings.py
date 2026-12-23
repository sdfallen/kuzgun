from freefall.open_links import REFUSED, link_error


def test_a_page_of_windows_settings_opens_by_its_bare_name():
    assert link_error("ms-settings:nightlight") is None
    assert link_error("ms-settings:network-wifi") is None


def test_nothing_may_follow_the_page_name():
    for name in ("ms-settings:display?activationSource=x", "ms-settings:a/b", "ms-settings-x:display", "file:///c:/x", "javascript:alert(1)"):
        assert link_error(name) == REFUSED
