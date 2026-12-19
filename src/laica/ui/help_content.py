"""Text of the Quick Start guide and the About screen (research H3).

Keys in the guide are written as ``{key:<action id>}`` and filled in from the action registry, so
the guide always shows the keys that really work. Everything here is bundled; nothing is fetched.
"""

from __future__ import annotations

import html
import importlib.metadata
import platform
import re

from laica.ui.shortcuts import ActionRegistry

LOCAL_ONLY = "LAICA works entirely on this computer. No photos, metadata or usage data leave it."

# (component, licence). Package metadata does not carry reliable licence fields, so this table is
# maintained by hand; versions are read at runtime.
LICENCES: list[tuple[str, str]] = [
    ("Python", "PSF-2.0"),
    ("Qt / PySide6", "LGPL-3.0"),
    ("rawpy", "MIT"),
    ("LibRaw", "LGPL-2.1 or CDDL-1.0"),
    ("Pillow", "MIT-CMU"),
    ("NumPy", "BSD-3-Clause"),
    ("ExifRead", "BSD-3-Clause"),
    ("Send2Trash", "BSD-3-Clause"),
    ("platformdirs", "MIT"),
    ("truststore", "MIT"),
    # Feature 005 (specs/005-face-recognition/contracts/licenses.md)
    ("OpenCV", "Apache-2.0"),
    ("FFmpeg (in the OpenCV package)", "LGPL-2.1"),
    ("YuNet face detector (model)", "MIT"),
    ("SFace face recognition (model)", "Apache-2.0"),
    # Feature 007 (specs/007-object-recognition/contracts/licenses.md)
    ("ONNX Runtime (AI models on the GPU)", "MIT"),
    ("YOLOX-tiny object detector (model)", "Apache-2.0"),
    ("U²-Net-p main subject (model; ONNX export by rembg, MIT)", "Apache-2.0"),
    # Feature 010 (specs/010-image-descriptions/contracts/licenses.md)
    ("OpenCLIP ViT-B/32 image and text (model)", "MIT"),
    ("Florence-2-base captions (model)", "MIT"),
]
_DISTRIBUTIONS = {
    "Qt / PySide6": "PySide6",
    "rawpy": "rawpy",
    "Pillow": "Pillow",
    "NumPy": "numpy",
    "ExifRead": "ExifRead",
    "Send2Trash": "Send2Trash",
    "platformdirs": "platformdirs",
    "OpenCV": "opencv-python-headless",
    "ONNX Runtime": "onnxruntime",
    "truststore": "truststore",
}

# Model files bundled with LAICA (component name in LICENCES → file in laica/models)
MODELS = {
    "YuNet face detector (model)": "face_detection_yunet_2023mar.onnx",
    "SFace face recognition (model)": "face_recognition_sface_2021dec_int8.onnx",
    "YOLOX-tiny object detector (model)": "object_detection_yolox_tiny.onnx",
    "U²-Net-p main subject (model; ONNX export by rembg, MIT)": "salient_u2netp.onnx",
}
# Feature 010: the description models, several files each (not in git; made by
# tests/tools/export_clip.py and tests/tools/fetch_florence2.py, or downloaded when missing:
# imaging/model_download.py)
DESCRIPTION_MODELS = {
    "OpenCLIP ViT-B/32 image and text (model)": ("clip_vitb32_image.onnx", "clip_vitb32_text.onnx"),
    "Florence-2-base captions (model)": ("florence2_base_vision.onnx", "florence2_base_embed.onnx",
                                         "florence2_base_encoder.onnx", "florence2_base_decoder.onnx"),
}


def object_list() -> str:
    """The named objects LAICA recognises (feature 007, FR-002), for the help."""
    from laica.core.subjects import OBJECT_NAMES

    return ", ".join(sorted(OBJECT_NAMES))


def licence_texts() -> dict[str, str]:
    """The licence files shipped in laica/licenses (name → text), README.txt first."""
    from importlib import resources

    root = resources.files("laica.licenses")
    names = sorted(p.name for p in root.iterdir() if p.name.endswith(".txt"))
    names.sort(key=lambda n: n != "README.txt")
    return {n: root.joinpath(n).read_bytes().decode("utf-8", errors="replace") for n in names}

QUICK_START_TEMPLATE = """
<h2>Quick start</h2>
<p>LAICA helps you go through a shoot quickly. Nothing is deleted until you confirm the
overview at the end, and every decision can be undone.</p>

<h3>1. Open a folder</h3>
<p>{key:file.open} opens a folder (or drop one on the window). A JPG and a RAW with the same
name are shown as one photo. {key:file.open_recent} lists recent folders. The photos of all
subfolders are shown too, each folder under its own heading; photos of two folders never share a
group, and a group's name starts with its folder's name (“Card10 - 14-30 Series 1”; Settings ▸ View
switches that off). {key:folder.next} / {key:folder.prev}
jump between the folders. {key:view.folder_sections} (“Separate folders”) treats the folder and its
subfolders as one folder instead — no headings, groups across folders — for this folder only; for
example when the camera split one series into 100… and 101… folders. Settings ▸ General ▸ Include
subfolders leaves the subfolders out entirely. {key:file.add_folder} adds another folder (with its
subfolders) to the open session — for example a second card on another drive; it appears after
the opened folder under its own name. {key:file.remove_folder} takes it out again; its decisions
are kept for when you add it back, and while its drive is not connected its photos are simply not
shown.</p>

<h3>2. Move through the photos</h3>
<p>Arrow keys move the selection. {key:view.larger} / {key:view.smaller} change the thumbnail
size (or pinch, or turn the wheel with {mod} held). {key:nav.next_unmarked} jumps to the next
photo you have not decided on yet.</p>

<h3>3. Decide</h3>
<p>{key:cull.keep} keeps, {key:cull.reject} rejects, {key:cull.clear} clears the mark.
{key:rate.1} … {key:rate.5} set a star rating, {key:rate.0} clears it. Rejecting changes no
file. {key:edit.undo} undoes any decision. With auto-advance on ({key:cull.auto_advance}), Keep and
Reject move on to the next photo you have not kept or rejected yet — stars do not count.</p>

<h3>4. Look closer</h3>
<p>{key:loupe.toggle} opens the large view. Turn the mouse wheel or pinch on the trackpad to
zoom where the pointer is (up to 200 %); swipe with two fingers or drag to move around.
{key:zoom.toggle} switches between fit and 100 %. The sidebar on the right is about the selected
photo (group, people, type, histogram, camera, lens and exposure); {key:view.sidebar} hides or
shows it. The status bar at the bottom shows the view, the filters, the background work, the
folder and your progress — click an item (or {key:status.view}, {key:status.filters}) for details.
Drag the line below a section to make it taller or smaller (double-click the line for its natural
size); LAICA remembers the sizes.
{key:loupe.leave} goes back to the gallery.</p>
<p>{key:edit.rotate_right} / {key:edit.rotate_left} turn a photo a quarter turn (in the gallery all
selected photos). {key:edit.crop} opens the crop tool: drag the frame or its corners,
{key:crop.aspect} steps through the aspect ratios, {key:crop.orientation} switches portrait and
landscape, the arrow keys move the frame ({key:crop.resize} resizes it), {key:crop.apply} applies it,
{key:crop.reset} goes back to the whole photo and {key:crop.cancel} leaves without changes. LAICA
shows rotated and cropped photos everywhere but never changes the files; {key:edit.undo} undoes
both.</p>

<h3>5. Series of photos</h3>
<p>LAICA groups photos taken close together that look alike, and shows each group on a faint
band with its name. {key:group.next} / {key:group.prev} jump between groups. When a group is
wrong: {key:group.merge_next} merges it with the next one, {key:group.split} splits it before the
selected photo, {key:group.move_next} / {key:group.move_prev} move the selected photos to the next
or previous group — or drag them onto another group. {key:group.rename} renames a group;
{key:view.groups} hides or shows the bands.</p>

<h3>6. Pick the best of each group</h3>
<p>Once the groups are right, {key:view.group_gallery} switches to the group gallery: every group
gets its own row (or rows), with the same thumbnail zoom. Keep the best frames with
{key:cull.keep}; {key:group.reject_rest} rejects the group's photos you have not marked and moves
on to the next group, {key:group.reject_all} rejects the whole group. For a closer look,
{key:compare.open} compares the group four at a time ({key:compare.grid_larger} /
{key:compare.grid_smaller} show more or fewer at once, up to 16): {key:compare.remove} rejects the weaker one
and the grid closes the gap, {key:compare.finish} keeps the photos that are left. Zooming moves
all photos together; {key:compare.link_zoom} unlinks them so that each photo zooms on its own. The panel in the bottom-left corner shows the keys for where you are;
{key:view.key_hints} hides it.</p>

<h3>7. HDRs, brackets and panoramas</h3>
<p>A small badge marks what the camera recorded: an in-camera HDR, a multiple exposure, a
panorama, or a frame of a bracket (exposure, ISO, film simulation, white balance, dynamic range,
focus). Frames that belong together form a <i>stack</i>, shown as one tile with its frame count;
a decision on the tile applies to all its frames. {key:stack.toggle} opens a stack to judge its
frames one by one ({key:loupe.toggle} on a stack's tile does the same) and closes it again;
{key:stack.cover} makes the selected frame the tile's photo, {key:stack.take_out} takes frames
out. LAICA also suggests hand-held panoramas and brackets the camera did not mark (yellow badge):
{key:stack.confirm} confirms a suggestion, {key:stack.dissolve} dissolves a stack, and
{key:stack.make} stacks the selected photos yourself. {key:stack.next} / {key:stack.prev} jump
between stacks; {key:filter.composites}, {key:filter.brackets}, {key:filter.panoramas} and
{key:filter.plain} show one kind of photo. Bursts stay single photos.</p>

<h3>8. People</h3>
<p>LAICA can find the faces in your photos — after you allow it once, and only on this computer.
Faces that look alike join the person library as “Unnamed person 1, 2 …” and appear in the
sidebar's People list ({key:people.focus} goes there, or right-click a row):
{key:people.name} names or renames one, {key:people.merge_next} merges it with the next; select
several (⌘ / Ctrl / Shift + click) and press {key:people.merge_selected}, or drag rows onto another
row, to make them one person;
{key:people.ignore} forgets faces you don't care about. With many people (a shoot with 60–100),
{key:people.board} opens the People window: every person, group and single face as a large tile,
look-alikes side by side — select tiles and press {key:board.merge}, or press {key:board.similar}
to bring the look-alikes of a tile to the front. {key:people.window_scope} switches to all folders
(the person library). Below the tiles are the faces of the selected one, most alike first;
{key:people.all_faces} shows them large. Merged two people by mistake? Select the faces that belong
to someone else and press {key:people.move_faces}. {key:people.filter_this}
shows only that person's photos ({key:people.filter_add_all} / {key:people.filter_add_any} add a
second person, together or either); {key:people.find} finds a person by typing a name. In other
folders LAICA suggests these people (marked “?”): {key:people.confirm} confirms the
suggestions in a photo, {key:people.confirm_person} all of a person. {key:people.frames} shows face
frames in the large view. {key:people.library} opens the person library, where {key:library.data} shows everything stored
about a person and you can delete a
person or clear all people data — that cannot be undone, and your photos are never touched.</p>

<h3>9. Suggested to remove</h3>
<p>LAICA looks at every photo on this computer and collects the obvious failures — black or white
frames, blurred photos, a soft face or main subject while something else is sharp, badly exposed or accidental
shots — after the last group, under a heading per reason (“Blurred”, “Black frame” …). Nothing is rejected
until you say so: {key:rejects.reject_all} rejects all of them (they stay in that section),
{key:cull.reject} one. {key:rejects.dismiss} (“Not a reject”), {key:cull.keep} or {key:cull.clear}
puts a photo back into its group — a single stays a single — and it is not suggested again.
{key:rejects.jump} goes to the section, {key:rejects.next} to the next suggestion,
{key:rejects.details} in the large view shows why. {key:view.sharpness_mask} colours the sharp
areas of any photo in the large view and the comparison. {key:rejects.group_duplicates}
marks the clearly softer photos of a group in place (dashed orange frame, “Weaker than …”, compared
with the group's sharpest photo); {key:rejects.group_reject_marked} rejects them.
How eager LAICA is, and which reasons it uses, is in the settings.</p>
<p><b>Duplicate</b>: a photo whose image is exactly the same as another one's — a second copy with
another name, other file dates or less EXIF. LAICA keeps the most complete copy (a JPG+RAW pair,
a real capture time, more camera details) and lists the others as “same picture as …”. To find
them it compares the thumbnails first and reads only those files in full. This check runs before
faces, subjects, sharpness and descriptions, and duplicates are not analysed further — unless you
take the suggestion back ({key:rejects.dismiss}): then the photo is analysed like any other.</p>

<h3>9a. Subjects and objects</h3>
<p>LAICA also finds, on this computer, what each photo is about: the <b>main subject</b> (whatever
stands out — a flower, a dog, a building) and everyday <b>objects</b> it can name (see the list
in About LAICA). Without a face, “Subject out of focus” checks the main subject itself, and a sharp
subject keeps a photo out of “Blurred”. Group suggestions follow the subject: a clear change of
subject starts a new group when the photos also look different or were taken further apart.
Once a day's photos are described (see Descriptions), groups also follow the content: photos of
the same scene from another angle or zoom stay together.
{key:people.frames} in the large view shows the subject's outline and the objects' frames
next to the face frames; the sidebar's Type section lists them. {key:people.find} finds objects
as well as persons (“dog”). The settings or the View menu switch it off — then everything
works as before.</p>

<h3>9b. Descriptions and search</h3>
<p>LAICA describes every photo in a few English sentences, on this computer (it takes a while
in the background; the selected photo comes first). It first reads what every photo shows — enough
for search, similar photos and groups, and several times faster — and writes the sentences after. The description is in the sidebar's Type
section — a suggestion, not a label; click a word to search for it, or
{key:describe.search_caption} to search for its short summary. {key:people.find} also takes free text (“rings on hands”,
“dog jumping into water”): the gallery shows the photos that match, best first, and
{key:filter.clear} brings all back. {key:describe.similar} shows the photos most like the
selected one, from any group. Groups without your own name are named by what they show
(“Beach at sunset”); when two groups would get the same name, a telling word or the start time is
added (“Rug on a wooden floor · checkered”). Searches work in English. The settings switch descriptions and content names
off. The two description models (about 475 MB) are downloaded once, only when you agree: LAICA
asks at start-up when they are missing (View ▸ “Download description models…” asks again);
nothing about your photos is sent.</p>

<h3>10. Finish</h3>
<p>{key:filter.mark_unmarked} and {key:filter.unrated} show what is still undecided.
{key:cull.finalize} (or {key:file.export}) opens <b>Finish</b>, one overview for the end of
culling: the kept photos are moved into one folder per group (singles together in “Singles”, each
stack in its own folder inside its group), the rejected photos go to the Trash, and unmarked
photos stay where they are. Exported files are named with the date and a running number in front
(“2026-06-01_0001_DSCF1234.RAF”), so they sort in shooting order; {key:finish.prefix_toggle} keeps
the original names. You can take photos or single files out of the Trash part,
{key:finish.export_toggle} / {key:finish.trash_toggle} switch a part off, and one confirmation runs
both. {key:cull.finish_group} finishes just the current group once all its photos are kept or
rejected — handy when you cull group by group. Photos from subfolders are exported as if they came
from one folder; their group names tell which folder they came from.
{key:finish.flat_toggle} (“All into one folder”) puts every kept photo directly into the export
folder, without a folder per group. A cropped photo is exported as it is plus a cropped copy
made from its JPEG (“…_crop.jpg”); its RAW file gets a small “.xmp” file with the crop, which
Lightroom and darktable apply (Affinity Photo shows the rating only). A photo without a JPEG gets
only the “.xmp” file.</p>

<h3>11. Anonymous mode</h3>
<p>{key:file.open_anonymous} opens a folder <b>anonymously</b>: you choose where its dataset file
goes (for example an encrypted drive, not inside the photo folder). Everything LAICA learns about
the shoot — decisions, groups, analysis, faces and names, the export log — is kept only in that one
file, together with the thumbnails (so a slow photo drive is read only once; about 50 kB per
photo). Nothing goes into LAICA's general catalog, the people database or the thumbnail cache, and
nothing from them is used: no earlier decisions, no names from other folders, no recent-folders
entry. Your normal settings apply; settings you change here stay in the dataset.
{key:file.open_dataset} continues a dataset later (if the folder moved, LAICA asks where it is
now). {key:file.delete_dataset} ends it: the file is overwritten and removed, and LAICA keeps
nothing of the shoot. {key:status.anonymous} shows where the dataset is.</p>
<p>What LAICA cannot control: photos moved to the Trash by Finish, the system's search index and
memory swap, and recent-items lists of the operating system. On SSDs and some file systems,
overwritten data can remain on the disk until it is reused; an encrypted drive protects it. LAICA
does not encrypt the dataset itself.</p>

<h3>12. What LAICA stores</h3>
<p>Settings ▸ Storage lists every file LAICA created on this computer — the catalog, the people
database, downloaded models and the caches — with size and location. {key:app.delete_all_data}
deletes all of them after you type <b>confirm</b> (the downloaded models can be kept); LAICA
closes and starts fresh next time. Your photos and anonymous datasets are not touched.</p>

<p>All shortcuts: {key:help.reference} (searchable) or {key:help.shortcuts} (quick sheet).</p>
"""

_PLACEHOLDER = re.compile(r"\{key:([a-z0-9_.]+)\}")


def placeholder_ids(template: str) -> set[str]:
    return set(_PLACEHOLDER.findall(template))


def render_quick_start(registry: ActionRegistry) -> str:
    from laica.ui.shortcuts import IS_MAC

    def key(match: re.Match[str]) -> str:
        label = registry.action(match.group(1)).shortcut_label()
        return f"<b>{html.escape(label)}</b>"

    text = QUICK_START_TEMPLATE.replace("{mod}", "⌘" if IS_MAC else "Ctrl")
    return _PLACEHOLDER.sub(key, text)


def component_versions() -> dict[str, str]:
    versions = {"Python": platform.python_version()}
    for name, dist in _DISTRIBUTIONS.items():
        try:
            versions[name] = importlib.metadata.version(dist)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = "—"
    try:
        import rawpy

        versions["LibRaw"] = str(rawpy.libraw_version) if not isinstance(rawpy.libraw_version, tuple) \
            else ".".join(str(v) for v in rawpy.libraw_version)
    except Exception:  # noqa: BLE001
        versions["LibRaw"] = "—"
    return versions


def laica_version() -> str:
    try:
        return importlib.metadata.version("laica")
    except importlib.metadata.PackageNotFoundError:
        from laica import __version__

        return __version__


def about_html() -> str:
    versions = component_versions()
    rows = "".join(
        f"<tr><td>{html.escape(name)}</td><td>&nbsp;{html.escape(versions.get(name, '—'))}&nbsp;</td>"
        f"<td>{html.escape(licence)}</td></tr>"
        for name, licence in LICENCES
    )
    return (
        f"<h2>LAICA</h2><p>Version {html.escape(laica_version())}</p>"
        f"<p>{html.escape(LOCAL_ONLY)}</p>"
        "<p><b>Bundled components</b></p>"
        f"<table cellspacing='2'>{rows}</table>"
        f"<p><b>Objects LAICA can name</b> (feature 007)<br>{html.escape(object_list())}</p>"
    )
