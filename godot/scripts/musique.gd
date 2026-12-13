extends Node
class_name Musique

## Rave mode music, and music clock for the lights and the dance.
##
## A 64-beat loop at 130 BPM (29.5 s), like the dance:
## - res://assets/musique/aist_waack.ogg: music of the AIST video the dance comes
##   from (AIST music mWA5), cut by tools/boucle_aist.py;
## - otherwise, the original beat rythme_130.wav (tools/rythme_rave.py), 32 beats.
## Loop start = time 0 of the dance in both files (AIST: first video frame, first
## beat at +3 ms): no offset to adjust.
## Web version: web/src/musique.mjs.

const BPM := 130.0
const BEAT := 60.0 / BPM
const LOOPS := {
	"res://assets/musique/aist_waack.ogg": ["musique de la vidéo AIST (mWA5)", -10.0],
	"res://assets/musique/rythme_130.wav": ["rythme original", -6.0],
}

## Title of the loaded loop.
var title := ""
## Sound muted; playback continues silently, lights and dance stay in sync.
var muted := false:
	set(value):
		muted = value
		_player.volume_db = -80.0 if muted else _volume

var _player := AudioStreamPlayer.new()
var _volume := 0.0
## Laps already played: the position carries on from one lap to the next,
## since the fallback loop is shorter than the dance.
var _laps := 0
var _last_position := 0.0


func _ready() -> void:
	add_child(_player)
	for path: String in LOOPS:
		if ResourceLoader.exists(path):
			_use(load(path))
			title = LOOPS[path][0]
			_volume = LOOPS[path][1]
			break
	muted = muted


func start() -> void:
	if _player.stream != null and not _player.playing:
		_laps = 0
		_last_position = 0.0
		_player.play()
		print("[musique] lecture titre=%s duree_s=%.3f" % [title, _player.stream.get_length()])


func stop() -> void:
	_player.stop()


func is_playing() -> bool:
	return _player.playing


## Seconds since the first beat, as heard (buffer and output latency
## subtracted).
func get_time() -> float:
	var position := _player.get_playback_position()
	var laps := _laps + (1 if _wrapped(position) else 0)
	return laps * _player.stream.get_length() + position + AudioServer.get_time_since_last_mix() - AudioServer.get_output_latency()


func _process(_delta: float) -> void:
	if not _player.playing:
		return
	var position := _player.get_playback_position()
	if _wrapped(position):
		_laps += 1
	_last_position = position


func _wrapped(position: float) -> bool:
	return position < _last_position - _player.stream.get_length() * 0.5


func _use(stream: AudioStream) -> void:
	if stream is AudioStreamWAV:
		var wav := stream as AudioStreamWAV
		wav.loop_mode = AudioStreamWAV.LOOP_FORWARD
		wav.loop_begin = 0
		wav.loop_end = roundi(wav.get_length() * wav.mix_rate)
	else:
		stream.set("loop", true)
	_player.stream = stream
