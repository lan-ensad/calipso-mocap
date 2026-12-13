// Rave mode music, and musical clock for the lights and the dance.
//
// A 64-beat loop at 130 BPM (29.5 s), like the dance, played seamlessly:
// - assets/musique/aist_waack.ogg: music of the AIST video the dance comes from (AIST music
//   mWA5), cut by tools/boucle_aist.py;
// - fallback (file missing or format rejected): original beat assets/musique/rythme_130.wav
//   (tools/rythme_rave.py), 32 beats.
// Loop start = time 0 of the dance in both files (AIST: first video frame, first beat at +3 ms):
// no offset to adjust.
// Same role in Godot: godot/scripts/musique.gd.

export const BPM = 130;
const BOUCLES = [
    { url: 'assets/musique/aist_waack.ogg', titre: 'musique de la vidéo AIST (mWA5)', volume: 0.32 },
    { url: 'assets/musique/rythme_130.wav', titre: 'rythme original', volume: 0.6 }
];

export class Musique {
    /** @param {(text: string) => void} log - Log function. */
    constructor(log) {
        this.log = log;
        this.titre = '';
        this.active = false;
        this.contexte = null;
        this.sortie = null;
        this.boucle = null;
        this.chargement = null;
        this._muet = false;
    }

    /** Sound muted; playback continues silently, lights and dance stay in sync. */
    get muet() {
        return this._muet;
    }

    set muet(valeur) {
        this._muet = valeur;
        this.sortie?.gain.setTargetAtTime(valeur ? 0 : this.volume, this.contexte.currentTime, 0.02);
    }

    /** Start the music; call from a user gesture (autoplay rules). */
    async start() {
        this.active = true;
        this.contexte ??= new AudioContext();
        this.contexte.resume();
        this.chargement ??= this._load();
        const tampon = await this.chargement;
        if (!tampon || !this.active || this.boucle) return;
        this.sortie = this.contexte.createGain();
        this.sortie.gain.value = this._muet ? 0 : this.volume;
        this.sortie.connect(this.contexte.destination);
        this.boucle = this.contexte.createBufferSource();
        this.boucle.buffer = tampon;
        this.boucle.loop = true;
        this.boucle.connect(this.sortie);
        this.depart = this.contexte.currentTime + 0.05;
        this.boucle.start(this.depart);
        this.log(`[musique] lecture titre=${this.titre} duree_s=${tampon.duration.toFixed(3)}`);
    }

    /** Stop the music. */
    stop() {
        this.active = false;
        this.boucle?.stop();
        this.boucle = null;
        this.sortie = null;
    }

    /**
     * Get the musical position, as heard.
     *
     * @returns {number|null} Seconds since the first beat, or null when not playing.
     */
    musicalTime() {
        if (!this.boucle || this.contexte.state !== 'running') return null;
        return this.contexte.currentTime - this.depart - (this.contexte.outputLatency || 0);
    }

    /** @returns {Promise<AudioBuffer|null>} First playable loop. */
    async _load() {
        for (const { url, titre, volume } of BOUCLES) {
            try {
                const r = await fetch(url);
                if (!r.ok) continue;
                const tampon = await this.contexte.decodeAudioData(await r.arrayBuffer());
                Object.assign(this, { titre, volume });
                return tampon;
            } catch (err) {
                this.log(`[musique] ${url} illisible : ${err.message}`);
            }
        }
        return null;
    }
}
