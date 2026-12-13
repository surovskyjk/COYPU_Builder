"""3D model import (T-192, ADR 0022 §2): glTF 2.0 and GLB (`gltf`), OBJ (`obj`) and IFC elements
(`ifc_elements`, through the optional ifcopenshell) read into one `ModelMesh`, mapped to the project's z-up
metres (`axes`), and written once as the internal mesh blob, stored by its SHA-256 (`mesh_blob`). Every
refusal is a `ModelError` with a stable key (`errors`). `job` is the target the server runs in its killable
worker."""
