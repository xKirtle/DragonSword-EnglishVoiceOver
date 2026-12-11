"""Run inside UnrealEditor-Cmd (-run=pythonscript). Imports every WAV under VO_SRC as a SoundWave.

The WAV's path relative to VO_SRC becomes its asset path under /Game, e.g.
  <VO_SRC>/Sound/Voice/Quest_Voice/C1_MQ001/Dialog_voc_1000101_050_Lute.wav
  -> /Game/Sound/Voice/Quest_Voice/C1_MQ001/Dialog_voc_1000101_050_Lute
"""
import os
import unreal

src = os.environ["VO_SRC"]
quality = int(os.environ.get("VO_QUALITY", "80"))  # Bink compression quality 1-100 (UE default 40)
tasks = []
for root, _, files in os.walk(src):
    for fn in files:
        if not fn.lower().endswith(".wav"):
            continue
        rel_dir = os.path.relpath(root, src).replace("\\", "/")
        t = unreal.AssetImportTask()
        t.filename = os.path.join(root, fn)
        t.destination_path = "/Game/" + ("" if rel_dir == "." else rel_dir)
        t.destination_name = os.path.splitext(fn)[0]
        t.replace_existing = True
        t.automated = True
        t.save = False
        tasks.append(t)

# The game's dialogue SoundClass (its "Dialogue volume" channel). A same-named placeholder here makes the
# cooked asset reference /Game/Sound/01_SoundClass/VOC_InGame_Dialog, which resolves to the game's own
# class at runtime; the placeholder itself is never packed. Needed for brand-new lines that have no
# game asset to graft into (grafted lines keep the game's own .uasset anyway).
SC_DIR, SC_NAME = "/Game/Sound/01_SoundClass", "VOC_InGame_Dialog"
sound_class = unreal.load_asset(f"{SC_DIR}/{SC_NAME}") or unreal.AssetToolsHelpers.get_asset_tools().create_asset(
    SC_NAME, SC_DIR, unreal.SoundClass, unreal.SoundClassFactory())
unreal.EditorAssetLibrary.save_loaded_asset(sound_class, only_if_is_dirty=False)   # unsaved, the cook drops the reference

unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks(tasks)
for t in tasks:
    for path in t.imported_object_paths:
        wave = unreal.load_asset(path)
        wave.set_editor_property("sound_asset_compression_type", unreal.SoundAssetCompressionType.BINK_AUDIO)
        wave.set_editor_property("compression_quality", quality)
        wave.set_editor_property("sound_class_object", sound_class)
        wave.set_editor_property("loading_behavior", unreal.SoundWaveLoadingBehavior.RETAIN_ON_LOAD)
        unreal.EditorAssetLibrary.save_loaded_asset(wave, only_if_is_dirty=False)
unreal.log(f"[VOEncoder] imported {len(tasks)} WAVs at quality {quality}")
