import sqlite3
from pathlib import Path

from conftest import image_files, make_jpeg, needs_model
from app import config
from app.db import DB


def post_item(client, photos=1, **fields):
    files = [("photos", (f"p{i}.jpg", make_jpeg(), "image/jpeg")) for i in range(photos)]
    return client.post("/api/items", data=fields, files=files)


def test_save_with_only_a_photo_then_fill_in_later(client):
    r = post_item(client)
    assert r.status_code == 200
    it = r.json()
    assert it["name"] == "" and len(it["images"]) == 1
    r = client.put(f"/api/items/{it['id']}", data={"name": "Later name", "brand": "Acme", "color": "black"})
    assert r.json()["name"] == "Later name" and r.json()["images"] == it["images"]


def test_nothing_to_save_is_rejected(client):
    assert client.post("/api/items", data={}).status_code == 422


def test_multiple_photos_and_optional_fields(client):
    it = post_item(client, photos=3, name="Jacket", url="example.com/jacket", price="$89.50", purchase_date="2025-03-04").json()
    assert len(it["images"]) == 3
    assert it["url"] == "https://example.com/jacket" and it["price"] == 89.5 and it["purchase_date"] == "2025-03-04"


def test_validation(client):
    assert post_item(client, name="x", price="abc").status_code == 422
    assert post_item(client, name="x", purchase_date="yesterday").status_code == 422
    assert post_item(client, name="x", url="javascript:alert(1)").status_code == 422
    bad = client.post("/api/items", data={"name": "x"}, files=[("photos", ("a.jpg", b"not an image", "image/jpeg"))])
    assert bad.status_code == 422
    assert client.get("/api/items").json() == []          # nothing half-saved
    assert post_item(client, name="x", url="localhost:8080/p").json()["url"] == "https://localhost:8080/p"


def test_png_with_transparency_and_add_more_photos(client):
    it = post_item(client, name="Tee").json()
    r = client.post(f"/api/items/{it['id']}/photos", files=[("photos", ("s.png", make_jpeg(mode="RGBA", fmt="PNG"), "image/png"))])
    assert r.status_code == 200 and len(r.json()["images"]) == 2


def test_photo_remove_and_make_primary(client):
    it = post_item(client, photos=2, name="Tee").json()
    second = it["images"][1]["id"]
    it2 = client.post(f"/api/photos/{second}/primary").json()
    assert it2["images"][0]["id"] == second
    it3 = client.delete(f"/api/photos/{second}").json()
    assert len(it3["images"]) == 1


def test_delete_item_removes_files(client):
    before = image_files()
    it = post_item(client, photos=2, name="Gone").json()
    assert len(image_files()) == len(before) + 4          # full + thumb for each
    assert client.delete(f"/api/items/{it['id']}").status_code == 200
    assert image_files() == before
    assert client.get(f"/api/items/{it['id']}").status_code == 404


def test_data_survives_restart(client):
    it = post_item(client, name="Persistent", notes="keep me").json()
    reopened = DB(config.DB_PATH)                          # a brand new connection = a new session
    row = reopened.get_item(it["id"])
    assert row["name"] == "Persistent" and row["notes"] == "keep me"
    assert len(reopened.images_for(it["id"])) == 1
    img = it["images"][0]["url"].split("/")[-1]
    assert (config.IMAGES_DIR / img).exists()


def test_text_search_filters_and_synonyms(client):
    post_item(client, name="Sweater", color="ivory", category="Tops", brand="A", description="ribbed")
    post_item(client, name="Jacket", color="black", category="Outerwear", brand="B")
    r = client.get("/api/search", params={"q": "cream ribbed sweater"}).json()
    assert [x["name"] for x in r["results"]][:1] == ["Sweater"]
    assert client.get("/api/search", params={"q": "", "category": "Outerwear"}).json()["results"][0]["name"] == "Jacket"
    assert len(client.get("/api/search", params={"q": "", "color": "cream"}).json()["results"]) == 1
    assert client.get("/api/search", params={"q": "jacket", "brand": "A"}).json()["results"] == []
    f = client.get("/api/facets").json()
    assert f["brands"] == ["A", "B"] and f["categories"] == ["Outerwear", "Tops"]


def test_html_in_fields_is_stored_as_text(client):
    it = post_item(client, name="<img src=x onerror=alert(1)>").json()
    assert it["name"] == "<img src=x onerror=alert(1)>"   # escaped by the UI (esc()), never interpreted


def test_media_path_traversal_blocked(client):
    assert client.get("/media/..%2Fwardrobe.db").status_code == 404
    assert client.get("/media/wardrobe.db").status_code == 404


def test_password_protection(client):
    config.PASSWORD = "s3cret"
    try:
        assert client.get("/api/items").status_code == 401
        assert client.get("/api/items", auth=("me", "wrong")).status_code == 401
        assert client.get("/api/items", auth=("me", "s3cret")).status_code == 200
    finally:
        config.PASSWORD = ""


@needs_model
def test_search_photo_is_temporary_and_ranks_by_best_image(client):
    a = post_item(client, name="A").json()
    b = post_item(client, name="B").json()
    # A gets a second, very different looking photo: B's colour. Ranking uses the BEST image per item.
    client.post(f"/api/items/{a['id']}/photos", files=[("photos", ("x.jpg", make_jpeg(color=(200, 30, 30)), "image/jpeg"))])
    client.post(f"/api/items/{b['id']}/photos", files=[("photos", ("y.jpg", make_jpeg(color=(30, 60, 200)), "image/jpeg"))])
    files_before = image_files()
    db_rows = sqlite3.connect(config.DB_PATH).execute("select count(*) from images").fetchone()[0]
    r = client.post("/api/search/photo", content=make_jpeg(color=(200, 30, 30)), headers={"content-type": "image/jpeg"}).json()
    assert [x["id"] for x in r["results"]] == [a["id"], b["id"]]       # one card per item
    assert r["results"][0]["similarity"] > r["results"][1]["similarity"]
    a_images = client.get(f"/api/items/{a['id']}").json()["images"]
    assert r["results"][0]["best_image_id"] == a_images[1]["id"]          # the red photo, not the first one
    assert image_files() == files_before                                 # nothing saved to disk
    assert sqlite3.connect(config.DB_PATH).execute("select count(*) from images").fetchone()[0] == db_rows


@needs_model
def test_search_photo_rejects_garbage_and_empty_catalog(client):
    assert client.post("/api/search/photo", content=b"nope").status_code == 422
    r = client.post("/api/search/photo", content=make_jpeg(), headers={"content-type": "image/jpeg"}).json()
    assert r["results"] == [] and r["weak"] and r["message"]
