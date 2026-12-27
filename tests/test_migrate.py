import importlib.util
import sys
import types
from pathlib import Path
from types import SimpleNamespace

from openwebui_honcho.core import derive_workspace_id

SALT = "a" * 32


def _load_migrate(monkeypatch, collections):
    fake_chromadb = types.ModuleType("chromadb")

    class FakeChromaClient:
        def list_collections(self):
            return [SimpleNamespace(name=name) for name in collections]

        def get_collection(self, name):
            return collections[name]

    fake_chromadb.PersistentClient = lambda path: FakeChromaClient()
    monkeypatch.setitem(sys.modules, "chromadb", fake_chromadb)

    path = Path(__file__).parents[1] / "scripts" / "migrate.py"
    spec = importlib.util.spec_from_file_location("migrate_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migrate_uses_per_user_workspaces(monkeypatch, tmp_path):
    class FakeCollection:
        def __init__(self, documents):
            self.documents = documents

        def get(self):
            return {"documents": self.documents}

    collections = {
        "user-memory-user-1": FakeCollection(["alice fact"]),
        "user-memory-user-2": FakeCollection(["bob fact"]),
    }
    module = _load_migrate(monkeypatch, collections)
    created = []
    migrations = []

    class FakeScope:
        def __init__(self, workspace_id, target_id):
            self.workspace_id = workspace_id
            self.target_id = target_id

        def create(self, items):
            migrations.append((self.workspace_id, self.target_id, items))

    class FakePeer:
        def __init__(self, workspace_id, peer_id):
            self.workspace_id = workspace_id
            self.peer_id = peer_id

        def conclusions_of(self, target):
            return FakeScope(self.workspace_id, target.peer_id)

    class FakeHoncho:
        def __init__(self, **kwargs):
            self.workspace_id = kwargs["workspace_id"]
            created.append(kwargs)

        def peer(self, peer_id):
            return FakePeer(self.workspace_id, peer_id)

    monkeypatch.setattr(module, "Honcho", FakeHoncho)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "migrate.py",
            "--chromadb-data-dir",
            str(tmp_path),
            "--honcho-api-key",
            "key",
            "--identity-salt",
            SALT,
        ],
    )

    module.main()

    expected_workspaces = [
        derive_workspace_id("user-1", "openwebui", SALT),
        derive_workspace_id("user-2", "openwebui", SALT),
    ]
    assert [item["workspace_id"] for item in created] == expected_workspaces
    assert [item[0] for item in migrations] == expected_workspaces
