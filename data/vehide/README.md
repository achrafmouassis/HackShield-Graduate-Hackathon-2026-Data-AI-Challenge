# VehiDE vehicle-damage dataset

VehiDE is the recommended dataset for the vehicle-damage assessment agent.

## Source

- [Kaggle dataset page](https://www.kaggle.com/datasets/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection)
- Listed size: about 2.35 GB
- Listed contents: 13,945 high-resolution photos, over 32,000 annotated instances, and JSON region files
- License listed on Kaggle: Apache 2.0

Verify the license and cite the source in the presentation. Keep the images outside Git.

## Local installation

### Option A. Kaggle website

1. Open the dataset page.
2. Select `Download`.
3. Extract the archive into `data/vehide/` locally.

### Option B. Kaggle CLI

After configuring Kaggle access locally:

```powershell
kaggle datasets download -d hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection -p data/vehide --unzip
```

Keep the Kaggle configuration and tokens outside the repository.

## Expected layout

The dataset page provides images and JSON annotation files. Names may differ between releases. Adjust the paths in your code while preserving the original dataset filenames.

```text
data/vehide/
  image/
  0Train_via_annos.json
  0Val_via_annos.json
```

## Demonstration

Use `data/sample-claim/` for a minimal demonstration without downloading VehiDE. Use VehiDE to train, test, or evaluate the vision agent.
