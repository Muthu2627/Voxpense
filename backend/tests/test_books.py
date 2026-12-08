"""Books: a person's own data, at most three books, rename and delete."""

from fastapi.testclient import TestClient

from app.main import app
from tests.conftest import sign_in


def _books(c):
    return c.get("/api/auth/me").json()["books"]


def _h(book_id):
    return {"X-Book-Id": str(book_id)}


def test_a_new_book_starts_with_cash_and_the_categories(client):
    me = client.post("/api/books", json={"name": "Shop"}).json()
    assert [b["name"] for b in me["books"]] == ["Paati's book", "Shop"]
    shop = me["books"][1]
    meta = client.get("/api/meta", headers=_h(shop["id"])).json()
    assert [(a["name"], a["is_default"]) for a in meta["accounts"]] == [("Cash", True)]
    assert len(meta["categories"]) == 30 and meta["book"] == {"id": shop["id"], "name": "Shop", "role": "OWNER", "member_count": 1}
    assert client.get("/api/transactions", params={"period": "all"}, headers=_h(shop["id"])).json()["count"] == 0
    # the first book still has its sample data
    assert client.get("/api/transactions", params={"period": "all"}).json()["count"] > 0


def test_without_the_header_the_first_book_is_used(client):
    client.post("/api/books", json={"name": "Shop"})
    assert client.get("/api/meta").json()["book"]["id"] == client.book_id


def test_at_most_three_books(client):
    assert client.post("/api/books", json={"name": "Two"}).status_code == 201
    assert client.post("/api/books", json={"name": "Three"}).status_code == 201
    res = client.post("/api/books", json={"name": "Four"})
    assert res.status_code == 409 and res.json()["code"] == "book_limit" and res.json()["limit"] == 3
    assert len(_books(client)) == 3


def test_joined_books_count_towards_the_limit(client, other):
    # Maran has his own book and creates one more: 2. Joining Paati's makes 3.
    other.post("/api/books", json={"name": "Maran 2"})
    code = client.post(f"/api/books/{client.book_id}/invites", json={"role": "MEMBER"}).json()["code"]
    assert other.post("/api/invites/accept", json={"code": code}).status_code == 200
    assert len(_books(other)) == 3
    assert other.post("/api/books", json={"name": "Too many"}).json()["code"] == "book_limit"
    # and a person already in three books cannot join a fourth
    with TestClient(app) as third:
        sign_in(third, "third@example.com", "Third")
        third.post("/api/books", json={"name": "b"})
        third.post("/api/books", json={"name": "c"})
        res = third.post("/api/invites/accept", json={"code": code})
        assert res.status_code == 409 and res.json()["code"] == "book_limit"


def test_a_book_of_someone_else_is_refused_never_swapped(client, other):
    res = other.get("/api/meta", headers=_h(client.book_id))
    assert res.status_code == 403 and res.json()["code"] == "not_member"
    assert other.get("/api/transactions", headers=_h(999)).status_code == 403


def test_rename_and_delete(client):
    two = client.post("/api/books", json={"name": "Two"}).json()["books"][1]["id"]
    client.post("/api/admin/reset", headers=_h(two))  # put data in it
    assert client.patch(f"/api/books/{two}", json={"name": "Farm"}).json()["books"][1]["name"] == "Farm"

    left = client.delete(f"/api/books/{two}").json()["books"]
    assert [b["id"] for b in left] == [client.book_id]
    assert client.get("/api/meta", headers=_h(two)).status_code == 403
    # the first book is untouched, and the only book cannot be deleted
    assert client.get("/api/transactions", params={"period": "all"}).json()["count"] > 0
    res = client.delete(f"/api/books/{client.book_id}")
    assert res.status_code == 409 and res.json()["code"] == "last_book"


def test_only_an_owner_renames_or_deletes(client, other):
    res = other.patch(f"/api/books/{client.book_id}", json={"name": "Mine now"})
    assert res.status_code == 403 and res.json()["code"] == "not_member"
    assert other.delete(f"/api/books/{client.book_id}").status_code == 403
