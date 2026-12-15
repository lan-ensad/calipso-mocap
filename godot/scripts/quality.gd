extends RefCounted
class_name Quality

## Decor quality levels, chosen from the "Qualité" menu.
##
## A level selects the decor files and the 3D render scale:
##   basse    decimated copies, at most 1 M gaussians (assets/decors/basse/),
##            for 2 GB of video memory and 8 GB of RAM;
##   moyenne  decimated copies, at most 2.5 M gaussians (assets/decors/moyenne/),
##            for 4 GB of video memory;
##   haute    original decors (4 to 5.7 M gaussians), for 8 GB of video memory.
## The copies are built by tools/sync_godot_assets.sh; a decor already under
## the level's count has no copy and is loaded from its original file. The
## light builds (tools/export_godot.sh) leave out the originals that have
## copies: haute is then disabled in the menu.
##
## Level at launch, in this order:
##   1. --qualite=basse|moyenne|haute option (this run only, not saved);
##      --qualite=auto: automatic level, ignoring the saved choice;
##   2. level chosen in the menu (user://reglages.cfg, key "qualite");
##   3. automatic level: the one adapted to this machine on an earlier launch
##      (key "qualite_auto"), otherwise basse, safe with 2 GB of video memory.
## In automatic mode the scene measures itself once a decor is shown (main.gd)
## and steps up or down one level, up to auto_ceiling(): Godot does not expose
## the size of the video memory, so the frame cost measured on the GPU stands
## for the power of the card, and haute is never picked automatically.

const ORDER: Array[StringName] = [&"basse", &"moyenne", &"haute"]
const LEVELS := {
	&"basse": {
		"label": "Qualité basse",
		"folder": "basse",
		"scale": 0.75,
		"detail": "Décors réduits à 1 million de gaussiennes au plus, rendu 3D à 75 % : 2 Go de mémoire vidéo, 8 Go de RAM",
	},
	&"moyenne": {
		"label": "Qualité moyenne",
		"folder": "moyenne",
		"scale": 1.0,
		"detail": "Décors réduits à 2,5 millions de gaussiennes au plus : 4 Go de mémoire vidéo, 16 Go de RAM",
	},
	&"haute": {
		"label": "Qualité haute",
		"folder": "",
		"scale": 1.0,
		"detail": "Décors d'origine, 4 à 5,7 millions de gaussiennes : 8 Go de mémoire vidéo, 16 Go de RAM",
	},
}
const SETTINGS_PATH := "user://reglages.cfg"
const SETTINGS_SECTION := "affichage"
const SETTINGS_KEY := "qualite"
const SETTINGS_AUTO_KEY := "qualite_auto"
## Highest level left to the automatic mode after a level proved too heavy.
const SETTINGS_LIMIT_KEY := "qualite_auto_max"
## Below this amount of RAM (GB), the automatic mode stays at the lowest level.
const LOW_RAM_GB := 12.0


static func is_level(level: StringName) -> bool:
	return LEVELS.has(level)


static func label(level: StringName) -> String:
	return str(LEVELS[level]["label"])


static func detail(level: StringName) -> String:
	return str(LEVELS[level]["detail"])


## Folder of the decimated copies under assets/decors/, "" for the originals.
static func folder(level: StringName) -> String:
	return str(LEVELS[level]["folder"])


static func render_scale(level: StringName) -> float:
	return float(LEVELS[level]["scale"])


## Level for this run: {level, auto (bool), source ("option", "reglage",
## "auto" or "auto-memorise")}.
static func resolve(option: String) -> Dictionary:
	if is_level(StringName(option)):
		return {"level": StringName(option), "auto": false, "source": "option"}
	if not option.is_empty() and option != "auto":
		push_warning("[qualite] niveau inconnu : %s (auto, basse, moyenne, haute)" % option)
	if option != "auto":
		var chosen := _load_setting(SETTINGS_KEY)
		if is_level(chosen):
			return {"level": chosen, "auto": false, "source": "reglage"}
	var adapted := _load_setting(SETTINGS_AUTO_KEY)
	if is_level(adapted) and ORDER.find(adapted) <= ORDER.find(auto_ceiling()):
		return {"level": adapted, "auto": true, "source": "auto-memorise"}
	return {"level": ORDER[0], "auto": true, "source": "auto"}


## Highest level the automatic mode may reach on this machine: basse with an
## integrated GPU (memory shared with the system, Apple Silicon included) or
## less than LOW_RAM_GB of RAM, moyenne otherwise; lowered below a level that
## proved too heavy on an earlier run (save_auto_limit).
static func auto_ceiling() -> StringName:
	var ceiling: StringName = &"moyenne"
	if RenderingServer.get_video_adapter_type() == RenderingDevice.DEVICE_TYPE_INTEGRATED_GPU:
		ceiling = &"basse"
	var ram := get_ram_gb()
	if ram > 0.0 and ram < LOW_RAM_GB:
		ceiling = &"basse"
	var limit := _load_setting(SETTINGS_LIMIT_KEY)
	if is_level(limit) and ORDER.find(limit) < ORDER.find(ceiling):
		ceiling = limit
	return ceiling


## Physical memory (GB), or -1 if unknown.
static func get_ram_gb() -> float:
	var physical := int(OS.get_memory_info().get("physical", -1))
	return physical / 1073741824.0 if physical > 0 else -1.0


## Level chosen in the menu, kept for the next launches.
static func save_choice(level: StringName) -> void:
	_save_setting(SETTINGS_KEY, String(level))


## Back to the automatic mode: forget the menu choice.
static func clear_choice() -> void:
	_save_setting(SETTINGS_KEY, "")


## Level adapted to this machine by the automatic mode.
static func save_auto(level: StringName) -> void:
	_save_setting(SETTINGS_AUTO_KEY, String(level))


## Highest level for the automatic mode ("" = no limit), set after a level
## proved too heavy, so that later launches do not climb back to it.
static func save_auto_limit(level: StringName) -> void:
	_save_setting(SETTINGS_LIMIT_KEY, String(level))


static func _load_setting(key: String) -> StringName:
	var settings := ConfigFile.new()
	if settings.load(SETTINGS_PATH) != OK:
		return &""
	return StringName(str(settings.get_value(SETTINGS_SECTION, key, "")))


static func _save_setting(key: String, value: String) -> void:
	var settings := ConfigFile.new()
	settings.load(SETTINGS_PATH)  # keep the other settings, if any
	settings.set_value(SETTINGS_SECTION, key, value)
	var error := settings.save(SETTINGS_PATH)
	if error != OK:
		push_warning("[qualite] réglage non enregistré (%s) : %s" % [SETTINGS_PATH, error_string(error)])


## 3D render scale: the GDGS compositor renders the splats at the internal
## size of the viewport, so the scale lowers the per-pixel and sorting work;
## the interface stays at full resolution.
## Bilinear in a headset (two views), FSR 1 on a screen.
static func apply_render_scale(viewport: Viewport, scale: float) -> void:
	viewport.scaling_3d_scale = clampf(scale, 0.25, 1.0)
	viewport.scaling_3d_mode = Viewport.SCALING_3D_MODE_FSR if scale < 1.0 and not viewport.use_xr \
		else Viewport.SCALING_3D_MODE_BILINEAR
