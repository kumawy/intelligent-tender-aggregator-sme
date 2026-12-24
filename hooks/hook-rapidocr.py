"""Bundle configuration and CPU inference, without unused models or fonts."""
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

datas = collect_data_files('rapidocr', includes=['*.yaml', '**/*.yaml'], excludes=['models/**', 'fonts/**'])
hiddenimports = collect_submodules('rapidocr.inference_engine.onnxruntime')
