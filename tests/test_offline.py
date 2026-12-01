"""Offline tests — exercise everything that needs no live PAW server:
URL building, OData query construction, path encoding, and config validation.

Run with:  uv run pytest   (or:  python -m pytest)
"""

import pytest

from PAWpy import PAWService, PAWConfigException, PAWVersionError
from PAWpy.Services.RestService import RestService
from PAWpy.Services.ContentService import ContentService
from PAWpy.Services.AdminService import AdminService
from PAWpy.Services.UIService import UIService
from PAWpy.Services.TM1ProxyService import TM1ProxyService, PROXY_PREFIX_V1
from PAWpy.Services.ContentV1Service import ContentV1Service
from PAWpy.Services.UserGroupService import UserGroupService
from PAWpy.Services.DatabaseService import DatabaseService
from PAWpy.Services.UserAdminService import UserAdminService
from PAWpy.Services.CloudAdminService import CloudAdminService
from PAWpy.Utils.Utils import odata_query, encode_path_twice, odata_value_list
from PAWpy.version_requirements import (
    parse_version,
    version_meets,
    min_version_for,
    is_supported,
    assert_supported,
    BASELINE_PAW_VERSION,
)


def make_paw():
    # connect=False skips authentication so no network call is made.
    return PAWService(
        host="paw.test.local",
        auth_mode="session",
        csrf_token="dummy",
        connect=False,
    )


# --------------------------- base url ------------------------------------ #
def test_base_url_https_default():
    rest = RestService(host="paw.test.local", auth_mode="session",
                       csrf_token="x", connect=False)
    assert rest.base_url == "https://paw.test.local"


def test_base_url_with_port_and_tenant_and_http():
    rest = RestService(host="host", port=9510, ssl=False,
                       auth_mode="session", csrf_token="x",
                       tenant_id="tenant-123", connect=False)
    assert rest.base_url == "http://host:9510/tenant-123"


# --------------------------- UI url builders ----------------------------- #
def test_book_url():
    paw = make_paw()
    url = paw.ui.book_url("/shared/myBook", embed=True)
    assert url.startswith("https://paw.test.local/ui?")
    assert "type=book" in url
    assert "embed=true" in url
    # path is URL-encoded
    assert "%2Fshared%2FmyBook" in url


def test_cube_viewer_by_server_cube_view():
    paw = make_paw()
    url = paw.ui.cube_viewer_url("Planning Sample", "plan_BudgetPlan", view="Budget Input")
    assert "type=cube-viewer" in url
    assert "cube=plan_BudgetPlan" in url
    assert "view=Budget%20Input" in url


def test_cube_viewer_requires_path_or_cube():
    paw = make_paw()
    with pytest.raises(ValueError):
        paw.ui.cube_viewer_url(server="Planning Sample")


def test_dimension_editor_omits_none():
    paw = make_paw()
    url = paw.ui.dimension_editor_url("Planning Sample", "plan_business_unit")
    assert "hierarchy=" not in url  # None dropped
    assert "dimension=plan_business_unit" in url


def test_websheet_url():
    paw = make_paw()
    url = paw.ui.websheet_url("App/Report", tm1_server="Planning Sample", admin_host="localhost")
    assert "type=websheet" in url and "Action=Open" in url


# --------------------------- OData helpers ------------------------------- #
def test_odata_query_only_includes_supplied():
    q = odata_query(filter="name eq 'x'", top=10)
    assert q == {"$filter": "name eq 'x'", "$top": 10}


def test_encode_path_twice():
    # space -> %20 -> %2520
    assert encode_path_twice("/a b") == "%252Fa%2520b"


def test_odata_value_list_handles_both_shapes():
    assert odata_value_list({"value": [1, 2]}) == [1, 2]
    assert odata_value_list([1, 2]) == [1, 2]
    assert odata_value_list({"other": 1}) == []


# --------------------------- TM1 proxy paths ----------------------------- #
def test_tm1_proxy_path():
    paw = make_paw()
    tm1 = paw.tm1("Planning Sample")
    # exercise the private path builder via build_url for assertion
    full = paw.rest.build_url(tm1._path("Cubes"))
    assert full == "https://paw.test.local/api/v0/tm1/Planning Sample/api/v1/Cubes"


def test_tm1_requires_database():
    paw = make_paw()
    with pytest.raises(ValueError):
        paw.tm1()  # no default database set


def test_tm1_proxy_v1_base():
    # PAW 2.1.21+/3.1.8+ exposes the proxy under /api/v1/tm1 instead of /api/v0/tm1.
    paw = PAWService(host="paw.test.local", auth_mode="session",
                     csrf_token="x", connect=False, tm1_proxy_base=PROXY_PREFIX_V1)
    tm1 = paw.tm1("Planning Sample")
    full = paw.rest.build_url(tm1._path("Cubes"))
    assert full == "https://paw.test.local/api/v1/tm1/Planning Sample/api/v1/Cubes"


def test_tm1_proxy_all_verbs_available():
    paw = make_paw()
    tm1 = paw.tm1("Planning Sample")
    for verb in ("get", "post", "patch", "put", "delete"):
        assert callable(getattr(tm1, verb))


# --------------------------- version requirements ------------------------ #
def test_parse_version_tolerant():
    assert parse_version("2.1.21") == (2, 1, 21)
    assert parse_version("v2.0") == (2, 0)
    assert parse_version("2.1.21-rc1") == (2, 1, 21)
    assert parse_version("") == ()
    assert parse_version("unknown") == ()


def test_version_meets():
    assert version_meets("2.1.21", "2.1.21") is True
    assert version_meets("2.1.22", "2.1.21") is True
    assert version_meets("2.1.20", "2.1.21") is False
    assert version_meets("2.2", "2.1.21") is True
    # unknown version never spuriously meets a requirement
    assert version_meets(None, "2.0.0") is False


def test_min_version_for_known_and_default():
    # legacy /pacontent/v1 is baseline-gated (live-validated on a 2.0.x build)
    assert min_version_for("content") == "2.0.0"
    assert min_version_for("content-v1") == "2.1.21"
    assert min_version_for("nonexistent-group") == BASELINE_PAW_VERSION


def test_is_supported_unknown_version_is_permissive():
    # Unknown server version -> PAWpy does not block.
    assert is_supported("content-v1", None) is True
    assert is_supported("content-v1", "2.1.20") is False
    assert is_supported("content-v1", "2.1.21") is True
    # legacy content group works on 2.0-era builds
    assert is_supported("content", "2.0.0") is True


def test_min_version_per_release_line():
    # IBM ships to two release lines at once ("new in 2.1.21 & 3.1.8"): a 3.x
    # build below 3.1.8 must NOT pass just because it exceeds 2.1.21.
    assert min_version_for("content-v1") == "2.1.21"
    assert min_version_for("content-v1", "2.1.22") == "2.1.21"
    assert min_version_for("content-v1", "3.1.0") == "3.1.8"

    assert is_supported("content-v1", "2.1.20") is False
    assert is_supported("content-v1", "2.1.21") is True
    assert is_supported("content-v1", "3.1.7") is False
    assert is_supported("content-v1", "3.1.8") is True

    with pytest.raises(PAWVersionError):
        assert_supported("tm1-proxy-v1", "3.1.0")
    assert_supported("tm1-proxy-v1", "3.1.8")  # no-op


def test_services_declare_api_group():
    assert ContentService.API_GROUP == "content"
    assert AdminService.API_GROUP == "admin"
    assert UIService.API_GROUP == "ui"
    assert TM1ProxyService.API_GROUP == "tm1-proxy"
    assert ContentV1Service.API_GROUP == "content-v1"
    assert UserGroupService.API_GROUP == "content-v1"


def test_content_v1_and_user_groups_wired():
    paw = make_paw()
    assert isinstance(paw.content_v1, ContentV1Service)
    assert isinstance(paw.user_groups, UserGroupService)
    # Both share the OAuth-era base and its version gate.
    assert paw.content_v1._base == "/api/v1/content"
    assert paw.user_groups._base == "/api/v1/content"
    paw.paw_version = "3.1.7"
    assert paw.supports("content-v1") is False
    paw.paw_version = "3.1.8"
    assert paw.supports("content-v1") is True


def test_content_v1_base_override():
    paw = PAWService(host="paw.test.local", auth_mode="session",
                     csrf_token="x", connect=False,
                     content_v1_base="/custom/content")
    assert paw.content_v1._base == "/custom/content"
    assert paw.user_groups._base == "/custom/content"


def test_content_v1_path_encoding():
    # Root folders pass through unchanged; nested paths are encoded once.
    assert ContentV1Service._enc("shared") == "shared"
    assert ContentV1Service._enc("shared/R&D") == "shared%2FR%26D"


def test_paw_service_version_gating():
    paw = make_paw()
    # No version set -> permissive.
    assert paw.paw_version is None
    assert paw.supports("content-v1") is True
    paw.assert_supported("content-v1")  # no-op

    assert paw.requires("content-v1") == "2.1.21"

    # Too-old version -> supports() False and assert raises.
    paw.paw_version = "2.1.20"
    assert paw.supports("content-v1") is False
    with pytest.raises(PAWVersionError):
        paw.assert_supported("content-v1")
    # ...but the legacy content group is baseline-gated and stays supported.
    assert paw.supports("content") is True

    # New enough -> supported again.
    paw.paw_version = "2.1.21"
    assert paw.supports("content-v1") is True
    paw.assert_supported("content-v1")


def test_paw_version_constructor_arg():
    paw = PAWService(host="paw.test.local", auth_mode="session",
                     csrf_token="x", connect=False, paw_version="2.1.21")
    assert paw.paw_version == "2.1.21"
    assert paw.supports("content") is True


# --------------------------- 2.1.24 / 2.1.25 admin surfaces --------------- #
def test_admin_surfaces_wired_and_gated():
    paw = make_paw()
    assert isinstance(paw.databases, DatabaseService)
    assert isinstance(paw.user_admin, UserAdminService)
    assert isinstance(paw.cloud_admin, CloudAdminService)
    assert paw.databases._base == "/api/v1/databases"
    assert paw.user_admin._base == "/api/v1/useradmin"
    assert paw.cloud_admin._base == "/api/v1/cloudadmin"
    assert DatabaseService.API_GROUP == "databases"
    assert UserAdminService.API_GROUP == "useradmin"
    assert CloudAdminService.API_GROUP == "cloudadmin"

    # Per-line minimums: 2.1.24 & 3.1.11 (databases / cloudadmin), 2.1.25 & 3.1.12 (useradmin).
    assert paw.requires("databases") == "2.1.24"
    assert min_version_for("databases", "3.1.0") == "3.1.11"
    assert min_version_for("useradmin", "3.1.0") == "3.1.12"
    paw.paw_version = "2.1.23"          # last build before these groups -> none supported
    assert paw.supports("databases") is False
    assert paw.supports("useradmin") is False
    assert paw.supports("cloudadmin") is False
    paw.paw_version = "2.1.24"
    assert paw.supports("databases") is True
    assert paw.supports("cloudadmin") is True
    assert paw.supports("useradmin") is False
    paw.paw_version = "3.1.12"
    assert paw.supports("useradmin") is True
    with pytest.raises(PAWVersionError):
        assert_supported("useradmin", "3.1.11")


def test_admin_surfaces_base_override():
    paw = PAWService(host="paw.test.local", auth_mode="session", csrf_token="x",
                     connect=False, databases_base="/x/db", useradmin_base="/x/ua",
                     cloudadmin_base="/x/ca")
    assert paw.databases._base == "/x/db"
    assert paw.user_admin._base == "/x/ua"
    assert paw.cloud_admin._base == "/x/ca"


def test_database_backup_type_validation():
    paw = make_paw()
    assert DatabaseService._backup_type("manual") == "MANUAL"
    assert DatabaseService._backup_type("AUTO") == "AUTO"
    with pytest.raises(ValueError):
        paw.databases.get_backups("db", "weekly")


def test_user_admin_add_user_to_group_requires_identifier():
    paw = make_paw()
    with pytest.raises(ValueError):
        paw.user_admin.add_user_to_group("g1")


def test_tm1_proxy_get_metrics_filters(monkeypatch):
    paw = make_paw()
    tm1 = paw.tm1("Planning Sample")
    calls = []

    def fake_get(path, params=None):
        calls.append((path, params))
        return {"value": [{"CubeName": None}]}

    monkeypatch.setattr(tm1, "get", fake_get)
    assert tm1.get_metrics() == [{"CubeName": None}]
    tm1.get_metrics(cube="Cube A")
    tm1.get_metrics(database_only=True)
    tm1.get_metrics(cube="Cube A", filter="(Foo eq 1)")
    assert calls == [
        ("Metrics()", None),
        ("Metrics()", {"$filter": "(CubeName eq 'Cube A')"}),
        ("Metrics()", {"$filter": "(CubeName eq null)"}),
        ("Metrics()", {"$filter": "(Foo eq 1)"}),
    ]


# --------------------------- config validation --------------------------- #
def test_bad_auth_mode_raises():
    with pytest.raises(PAWConfigException):
        RestService(host="h", auth_mode="banana", connect=False)


def test_oauth_requires_token_url():
    with pytest.raises(PAWConfigException):
        RestService(host="h", auth_mode="oauth", client_id="a",
                   client_secret="b", connect=True)
