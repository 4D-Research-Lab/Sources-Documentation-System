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

The add-on adds a panel to the 3D Viewport sidebar (N) → "Sources" tab.

## Workflow

1. **Build the source library.** Add the sources you use, with their source-criticism details.

   ![Source library]()
   <img width="356" height="350" alt="image" src="https://github.com/user-attachments/assets/6f325a13-398b-40da-b9b2-d02484ea0aae" />


3. **Link sources to the model.** Select an object or collection and assign one or more sources.

   ![Linking sources](docs/images/link-sources.png)


4. **Add reconstruction notes.** Describe the reconstruction decisions for the project, building or collection.

   ![Notes](docs/images/notes.png)

5. **Export.** Choose the export options and export to GLB/glTF. The source and note data is embedded in the file.

   ![Export](docs/images/export.png)

6. **View.** Open the exported file in a compatible viewer.

## Export format

Export metadata is stored in the glTF `asset.extras.hist` object. Source references and notes are stored as custom `extras` on the exported nodes, matched by node name.

## Version

Current version: 2.5.0

## License

TODO
