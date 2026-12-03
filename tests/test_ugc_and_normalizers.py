import atexit
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT_DIR / "scripts"
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

# Isolate api_ugc import from real scripts/ugc_data/submissions.db
_IMPORT_TMP_DIR = tempfile.TemporaryDirectory(prefix="jianlai_ugc_import_")
atexit.register(_IMPORT_TMP_DIR.cleanup)
os.environ.setdefault("ADMIN_TOKEN", "test-admin-token")
os.environ["UGC_DIR"] = _IMPORT_TMP_DIR.name

import api_ugc  # noqa: E402
import character_merger  # noqa: E402
import relation_normalizer  # noqa: E402

VALID_PNG_BYTES = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"


@pytest.fixture()
def ugc_env(tmp_path, monkeypatch):
    """Provide an isolated TestClient + temporary SQLite DB and image folder."""
    db_path = tmp_path / "submissions.db"
    img_dir = tmp_path / "pending_images"
    img_dir.mkdir()
    monkeypatch.setattr(api_ugc, "DB_PATH", str(db_path))
    monkeypatch.setattr(api_ugc, "IMAGES_DIR", str(img_dir))
    api_ugc.init_db(str(db_path))
    return TestClient(api_ugc.app), db_path, img_dir


def test_init_db_migrates_legacy_9col_table_idempotently(tmp_path):
    legacy_db = tmp_path / "legacy.db"
    conn = sqlite3.connect(legacy_db)
    conn.execute(
        """
        CREATE TABLE submissions (
            id TEXT PRIMARY KEY,
            openid TEXT NOT NULL,
            entry_name TEXT NOT NULL,
            suggestion_type TEXT NOT NULL,
            content TEXT,
            image_path TEXT,
            status TEXT DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            field TEXT
        )
        """
    )
    conn.execute(
        """
        INSERT INTO submissions (id, openid, entry_name, suggestion_type, content, status, field)
        VALUES ('legacy-1', 'dev_old', '陈平安', '补充', '旧数据', 'approved', 'bio')
        """
    )
    conn.commit()
    conn.close()

    # Run twice to verify idempotency
    api_ugc.init_db(str(legacy_db))
    api_ugc.init_db(str(legacy_db))

    conn = sqlite3.connect(legacy_db)
    cols = [row[1] for row in conn.execute("PRAGMA table_info(submissions)").fetchall()]
    row = conn.execute(
        "SELECT id, entry_name, entry_type, content, status FROM submissions WHERE id = 'legacy-1'"
    ).fetchone()
    conn.close()

    assert "entry_type" in cols
    assert len(cols) == 10
    assert row == ("legacy-1", "陈平安", "", "旧数据", "approved")


def test_submit_text_with_and_without_entry_type(ugc_env):
    client, db_path, _ = ugc_env

    resp_with_type = client.post(
        "/jianlai/api/ugc/submit_text",
        json={
            "openid": "dev_user_1",
            "entry_name": "齐静春",
            "entry_type": "人物",
            "suggestion_type": "内容补充",
            "field": "bio",
            "content": "骊珠洞天山崖书院山主",
        },
    )
    assert resp_with_type.status_code == 200

    resp_without_type = client.post(
        "/jianlai/api/ugc/submit_text",
        json={
            "openid": "dev_user_2",
            "entry_name": "落魄山",
            "suggestion_type": "精准报错",
            "field": "description",
            "content": "补充描述",
        },
    )
    assert resp_without_type.status_code == 200

    conn = sqlite3.connect(db_path)
    rows = conn.execute(
        "SELECT entry_name, entry_type, suggestion_type, field FROM submissions ORDER BY entry_name"
    ).fetchall()
    conn.close()

    assert rows == [
        ("落魄山", "", "精准报错", "description"),
        ("齐静春", "人物", "内容补充", "bio"),
    ]


def test_upload_image_with_entry_type_and_reject_invalid_image(ugc_env):
    client, db_path, img_dir = ugc_env

    # Valid upload with entry_type
    resp_ok = client.post(
        "/jianlai/api/ugc/upload_image",
        data={
            "openid": "dev_img_1",
            "entry_name": "宁姚",
            "entry_type": "人物",
            "suggestion_type": "精准报错",
            "field": "avatar",
            "content": "",
        },
        files={"file": ("ningyao.png", VALID_PNG_BYTES, "image/png")},
    )
    assert resp_ok.status_code == 200

    # Backward-compatible upload without entry_type
    resp_compat = client.post(
        "/jianlai/api/ugc/upload_image",
        data={
            "openid": "dev_img_2",
            "entry_name": "初一",
            "suggestion_type": "内容补充",
            "field": "image",
        },
        files={"file": ("chuyi.png", VALID_PNG_BYTES, "image/png")},
    )
    assert resp_compat.status_code == 200

    # Invalid magic bytes even with .png extension -> 400
    resp_bad_magic = client.post(
        "/jianlai/api/ugc/upload_image",
        data={
            "openid": "dev_img_3",
            "entry_name": "陈平安",
            "suggestion_type": "内容补充",
        },
        files={"file": ("fake.png", b"not-an-image", "image/png")},
    )
    assert resp_bad_magic.status_code == 400

    # Invalid extension even with valid magic bytes -> 400
    resp_bad_ext = client.post(
        "/jianlai/api/ugc/upload_image",
        data={
            "openid": "dev_img_3",
            "entry_name": "陈平安",
            "suggestion_type": "内容补充",
        },
        files={"file": ("evil.txt", VALID_PNG_BYTES, "text/plain")},
    )
    assert resp_bad_ext.status_code == 400

    conn = sqlite3.connect(db_path)
    rows = conn.execute(
        "SELECT entry_name, entry_type, image_path FROM submissions ORDER BY entry_name"
    ).fetchall()
    conn.close()

    assert len(rows) == 2
    assert rows[0][0] == "初一" and rows[0][1] == ""
    assert rows[1][0] == "宁姚" and rows[1][1] == "人物"
    assert len(list(img_dir.glob("*.png"))) == 2


def test_rate_limit_10_per_openid(ugc_env):
    client, _, _ = ugc_env

    for i in range(10):
        resp = client.post(
            "/jianlai/api/ugc/submit_text",
            json={
                "openid": "dev_spammer",
                "entry_name": "陈平安",
                "entry_type": "人物",
                "suggestion_type": "内容补充",
                "content": f"第{i + 1}条",
            },
        )
        assert resp.status_code == 200

    resp_11 = client.post(
        "/jianlai/api/ugc/submit_text",
        json={
            "openid": "dev_spammer",
            "entry_name": "陈平安",
            "entry_type": "人物",
            "suggestion_type": "内容补充",
            "content": "第11条应被限流",
        },
    )
    assert resp_11.status_code == 429

    # Different openid should not be blocked
    resp_other = client.post(
        "/jianlai/api/ugc/submit_text",
        json={
            "openid": "dev_other_user",
            "entry_name": "陈平安",
            "suggestion_type": "内容补充",
            "content": "正常提交",
        },
    )
    assert resp_other.status_code == 200


def test_character_merger_aliases_and_merge():
    assert character_merger.get_canonical_name("陈浊流") == "陈平安"
    assert character_merger.get_canonical_name("绣虎") == "崔瀺"
    assert character_merger.get_canonical_name("不存在的角色") == "不存在的角色"

    main_char = {
        "name": "陈平安",
        "aliases": ["小平安"],
        "bio_list": ["泥瓶巷少年"],
        "bio_summary": "",
        "cultivation_log": [{"state": "止境", "chapter": "第100章"}],
        "factions": ["落魄山"],
        "tags": ["剑修"],
        "quotes": ["遇事不决，可问春风"],
        "relations": {
            "崔瀺": {"type": ["师徒"], "strength": 80, "evidence": ["文圣一脉"]},
        },
    }
    alias_char = {
        "name": "陈浊流",
        "aliases": ["陈旧", "小平安"],
        "bio_list": ["泥瓶巷少年", "剑气长城隐官"],
        "bio_summary": "落魄山山主",
        "cultivation_log": [{"state": "飞升境", "chapter": "第900章"}],
        "factions": ["落魄山", "剑气长城"],
        "tags": ["武夫", "剑修"],
        "quotes": ["道理要讲"],
        "relations": {
            "绣虎": {"type": ["亦师亦友", "师徒"], "strength": 95, "evidence": ["赠剑"]},
            "白衣少年": {"type": ["师徒"], "strength": 90, "evidence": ["收徒"]},
        },
    }

    merged = character_merger.merge_character_data(main_char, alias_char)
    assert merged["aliases"] == ["小平安", "陈浊流", "陈旧"]
    assert merged["bio_list"] == ["泥瓶巷少年", "剑气长城隐官"]
    assert merged["bio_summary"] == "落魄山山主"
    assert merged["factions"] == ["落魄山", "剑气长城"]
    assert merged["tags"] == ["剑修", "武夫"]
    assert len(merged["quotes"]) == 2
    assert len(merged["cultivation_log"]) == 2
    # "绣虎" resolves to "崔瀺" and merges with existing relation
    assert merged["relations"]["崔瀺"]["type"] == ["师徒", "亦师亦友"]
    assert merged["relations"]["崔瀺"]["strength"] == 95
    assert merged["relations"]["崔瀺"]["evidence"] == ["文圣一脉", "赠剑"]
    # "白衣少年" resolves to "崔东山"
    assert "崔东山" in merged["relations"]


def test_relation_normalizer_core():
    assert relation_normalizer.normalize_relation_type(["师徒/利用", "信任"]) == "师徒"
    assert relation_normalizer.normalize_relation_type(["朋友"]) == "友谊"
    assert relation_normalizer.normalize_relation_type(["完全未知关系"]) == "其他"

    reversed_types = relation_normalizer.get_reverse_types(["师徒/朋友", "父子"])
    assert reversed_types == ["弟子/朋友", "子女"]

    categories = relation_normalizer.get_all_categories()
    assert "师徒" in categories and "其他" in categories
    assert relation_normalizer.get_category_color("师徒").startswith("#")
    assert relation_normalizer.get_category_color("不存在类别") == categories["其他"]["color"]
