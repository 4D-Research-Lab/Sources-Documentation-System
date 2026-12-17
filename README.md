# Historical Source Documentation

A Blender 4.5 add-on for documenting the sources behind historical 3D reconstructions. It manages a source-criticism library, links sources and reconstruction notes to your model, and embeds them in exported glTF/GLB files. The exported files can be read by a web viewer (e.g. a Babylon.js viewer).

## Features

- **Source library**: create and manage archival and other sources in one place, with source-criticism information.
- **Source linking**: attach sources to objects and collections in the scene.
- **Reconstruction notes**: record notes on how and why parts were reconstructed, at project, building and collection level.
- **glTF/GLB export**: uses Blender's built-in glTF exporter, then adds the source and note data as custom node extras.
- **Export metadata**: writes export information (schema, add-on version, export date, blend file) to `asset.extras.hist`.
- **Viewer-ready output**: exported files carry their documentation, so a viewer can show sources and notes without a separate database.

## Requirements

- Blender 4.5

## Installation

1. Download the latest release (`.zip`) from the [Releases](../../releases) page.
2. In Blender, go to **Edit → Preferences → Add-ons → Install from Disk…** and select the `.zip`.
3. Enable **Historical Source Documentation**.

## Interface

The add-on adds a panel to the **TODO: 3D Viewport sidebar (N) → "Sources" tab**.

![Overview of the add-on panel](https://github.com/user-attachments/assets/07c64044-b247-457e-80df-2a6a3c00b933)

| Section | Purpose |
|---|---|
| **Source Library** | Add, edit and remove sources. |
| **Object / Collection Sources** | Link library sources to the active object or collection. |
| **Notes** | Write reconstruction notes for the selected element. |
| **Export** | Choose export options and write the GLB/glTF file. |

*TODO: adjust the section names to match the add-on and add a screenshot for each section.*

## Workflow

1. **Build the source library.** Add the sources you use, with their source-criticism details.

   ![Source library](docs/images/source-library.png)

2. **Link sources to the model.** Select an object or collection and assign one or more sources.

   ![Linking sources](docs/images/link-sources.png)


3. **Add reconstruction notes.** Describe the reconstruction decisions for the project, building or collection.

   ![Notes](docs/images/notes.png)

4. **Export.** Choose the export options and export to GLB/glTF. The source and note data is embedded in the file.

   ![Export](docs/images/export.png)

5. **View.** Open the exported file in a compatible viewer.

## Export format

Export metadata is stored in the glTF `asset.extras.hist` object. Source references and notes are stored as custom `extras` on the exported nodes, matched by node name.

## Version

Current version: 2.5.0

## License

TODO
