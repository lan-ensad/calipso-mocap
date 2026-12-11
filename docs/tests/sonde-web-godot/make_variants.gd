extends SceneTree

## Mesure des pistes de réduction de poids d'un décor GDGS (piste d) et
## production des ressources allégées embarquées par les exports de mesure.
##
## Exécution (sans interface) :
##   godot --headless --path . -s res://probe/make_variants.gd -- <entrée.sog> <sortie_sans_extension> [--full]
## Produits :
##   <sortie>.lean.res   GaussianResource sans point_data_float, compressée (Zstd par blocs, FLAG_COMPRESS)
##   <sortie>.blob       mêmes données en Zstd d'un seul tenant (fichier non-ressource, chargé par probe.gd)
##   --full : aussi <sortie>.full.z.res (ressource GDGS complète compressée), pour comparaison
## Mesures affichées : temps de décodage, tailles, ratios de compression du bloc
## point_data_byte + xyz en Zstd et gzip d'un seul tenant.

const SogDecoder := preload("res://addons/gdgs/importers/decoders/sog_decoder.gd")
const Builder := preload("res://addons/gdgs/importers/builders/gaussian_resource_builder.gd")


func _init() -> void:
	var args := OS.get_cmdline_user_args()
	if args.size() < 2:
		printerr("usage : -- <entrée.sog> <sortie_sans_extension> [--full]")
		quit(1)
		return
	var src := args[0]
	var out := args[1]
	var with_full := args.has("--full")

	var t0 := Time.get_ticks_usec()
	var decoded: Dictionary = SogDecoder.decode(src)
	var t1 := Time.get_ticks_usec()
	if not bool(decoded.get("ok", false)):
		printerr("décodage impossible : ", decoded.get("message", ""))
		quit(1)
		return
	var built: Dictionary = Builder.build(decoded["canonical"])
	var t2 := Time.get_ticks_usec()
	var res: Resource = built["resource"]
	var count := int(res.get("point_count"))
	print("[variants] %s count=%d decode_ms=%.0f build_ms=%.0f" % [src, count, (t1 - t0) / 1000.0, (t2 - t1) / 1000.0])

	if with_full:
		_save(res, out + ".full.z.res", ResourceSaver.FLAG_COMPRESS)

	res.set("point_data_float", PackedFloat32Array())
	_save(res, out + ".lean.res", ResourceSaver.FLAG_COMPRESS)
	_save_blob(res, out + ".blob")

	# Compression d'un seul tenant (fenêtre longue), pour situer FLAG_COMPRESS
	# qui compresse par blocs de 4 Kio.
	var blob: PackedByteArray = res.get("point_data_byte")
	var xyz_bytes: PackedByteArray = (res.get("xyz") as PackedVector3Array).to_byte_array()
	var raw_size := blob.size() + xyz_bytes.size()
	for mode in [FileAccess.COMPRESSION_ZSTD, FileAccess.COMPRESSION_GZIP]:
		var tc := Time.get_ticks_usec()
		var packed := blob.compress(mode)
		var td := Time.get_ticks_usec()
		var unpacked := packed.decompress(blob.size(), mode)
		var te := Time.get_ticks_usec()
		print("[variants] blob mode=%s raw_mb=%.1f packed_mb=%.1f ratio=%.2f compress_ms=%.0f decompress_ms=%.0f ok=%s" % [
			"zstd" if mode == FileAccess.COMPRESSION_ZSTD else "gzip",
			raw_size / 1048576.0, (packed.size() + xyz_bytes.size()) / 1048576.0,
			float(packed.size() + xyz_bytes.size()) / raw_size,
			(td - tc) / 1000.0, (te - td) / 1000.0, unpacked == blob])
	quit(0)


## Blob « GSB1 » : en-tête, taille décompressée (64 bits), puis
## var_to_bytes({point_count, aabb, point_data_byte, xyz}) compressé en Zstd
## d'un seul tenant. Rechargement sans boucle GDScript : decompress() puis
## bytes_to_var(), deux opérations en C++ (voir probe.gd, source « blob: »).
func _save_blob(res: Resource, path: String) -> void:
	var t0 := Time.get_ticks_usec()
	var payload := var_to_bytes({
		"point_count": res.get("point_count"),
		"aabb": res.get("aabb"),
		"point_data_byte": res.get("point_data_byte"),
		"xyz": res.get("xyz"),
	})
	var packed := payload.compress(FileAccess.COMPRESSION_ZSTD)
	var file := FileAccess.open(path, FileAccess.WRITE)
	file.store_buffer("GSB1".to_ascii_buffer())
	file.store_64(payload.size())
	file.store_buffer(packed)
	file.close()
	var t1 := Time.get_ticks_usec()
	print("[variants] blob %s size_mb=%.1f raw_mb=%.1f write_ms=%.0f" % [
		path, (packed.size() + 12) / 1048576.0, payload.size() / 1048576.0, (t1 - t0) / 1000.0])


func _save(res: Resource, path: String, flags: int) -> void:
	var t0 := Time.get_ticks_usec()
	var err := ResourceSaver.save(res, path, flags)
	var t1 := Time.get_ticks_usec()
	var size := FileAccess.open(path, FileAccess.READ).get_length() if err == OK else -1
	var t2 := Time.get_ticks_usec()
	var loaded := ResourceLoader.load(path, "", ResourceLoader.CACHE_MODE_IGNORE)
	var t3 := Time.get_ticks_usec()
	print("[variants] save %s err=%d size_mb=%.1f save_ms=%.0f load_ms=%.0f loaded=%s" % [
		path, err, size / 1048576.0, (t1 - t0) / 1000.0, (t3 - t2) / 1000.0, loaded != null])
