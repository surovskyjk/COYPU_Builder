# tools/restructure

These scripts and maps record the P2.M0 restructure (ADR 0012, T-164): `apply_backend.py` with
`backend_map.toml` moved the backend into the packages of `backend/packages/`, and `apply_client.py` with
`client_map.toml` moved the Godot client into the feature addons of `client/addons/`.

They are kept as the record of that move and are no longer maintained. Files added since are not in the maps,
and a file the maps name may since have moved or gone, so `apply_client.py --check` now stops: it lists client
files the map does not place and a map entry whose file no longer exists. CI does not run the scripts or their
test. The package and addon rules they set up are enforced by `tools/check_deps.py`.
