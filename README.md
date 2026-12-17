_Addon generated with AI (mostly claude 4/5) using the AI chat of the University of Amsterdam_
# Historical Source Documentation

A Blender 4.5 add-on for documenting the sources behind historical 3D reconstructions. It manages a source library, links sources and reconstruction notes to your model, and embeds them in exported glTF/GLB files. The exported files can be read by a web viewer (e.g. a Babylon.js viewer).

## Features

- **Source library**: create and manage archival and other sources in one place, with source reliability information.
- **Source linking**: attach sources to objects and collections in the scene.
- **Object dependent notes**: add notes to objects about how a specific source was used.
- **glTF/GLB export**: uses Blender's built-in glTF exporter, then adds the source and note data as custom node extras.
- **Export metadata**: writes exported model information (schema, add-on version, export date, blend file, georeference information, author and organisation) to `asset.extras.hist`.



- **Object dependent notes**: add notes to objects about how a specific source was used.
- **Export selected objects or selected collections**, as a single file or as separate files
- **Collection hierarchy** is preserved in the export; only collections that are actually used become nodes.
- **Hidden objects and collections are not exported**
- **Export metadata**: writes exported model information (schema, add-on version, export date, blend file, author and organisation) to `asset.extras.hist`.
- **Viewer-ready output**: exported files carry their documentation, so a viewer can show sources and notes without a separate database.
- **Separate text report** of all objects and their sources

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

<img width="356" height="350" alt="image" src="https://github.com/user-attachments/assets/6f325a13-398b-40da-b9b2-d02484ea0aae" />
<img width="365" height="252" alt="image" src="https://github.com/user-attachments/assets/45f6bdfc-eb2a-436b-8a98-da7e66d090ef" />
   
3. **Link sources to the model.** Select an object or collection and assign one or more sources.

<img width="369" height="318" alt="image" src="https://github.com/user-attachments/assets/9ecb5277-382a-44c6-9c3c-2c59ce974d77" />

4. **Add reconstruction notes.** Describe the reconstruction decisions for the project, building or collection.

5. **Export.** Choose the export options and export to GLB/glTF. The source and note data is embedded in the file.

<img width="365" height="343" alt="image" src="https://github.com/user-attachments/assets/1d2c1612-d3d0-4e78-9fe2-b1f3ceefe3ff" />

6. **View.** Open the exported file in a compatible viewer.

## Export format

Export metadata is stored in the glTF `asset.extras.hist` object. Source references and notes are stored as custom `extras` on the exported nodes, matched by node name.

## Data from other add-ons

This add-on adds the following metadata to the export. Their presence and value relies on separate addons.

| Data | Set by | Read from | Exported as |
|---|---|---|---|
| Uncertainty | Separate uncertainty add-on | Object properties `uncertainty_index`, `uncertainty_label` | `extras.hist.uncertainty.index` / `.label` on the object node |
| Georeference | Blender GIS | Scene properties `SRID`, `crs x`, `crs y` | `asset.extras.hist.georeference.srid` / `.crs_x` / `.crs_y` |

If a property is missing, that value is simply left out.

