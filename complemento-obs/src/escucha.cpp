#include "escucha.hpp"

#include <algorithm>
#include <cmath>

constexpr double GUARDA = 40; // segundos que caben

bool Escucha::empezar(const std::vector<std::string> &nombres, std::string &error)
{
	parar();
	audio_t *audio = obs_get_audio();
	if (!audio) {
		error = "OBS no tiene el audio activo.";
		return false;
	}
	tasa_ = int(audio_output_get_sample_rate(audio));
	bocas_ = int(audio_output_get_channels(audio));
	tope_ = size_t(GUARDA * tasa_);
	std::vector<Canal> nuevos;
	for (auto &n : nombres) {
		OBSSourceAutoRelease f = obs_get_source_by_name(n.c_str());
		if (!f) {
			error = "Ya no existe la fuente «" + n + "».";
			return false;
		}
		if (obs_source_muted(f)) {
			error = "«" + n + "» está en silencio. Actívalo en el mezclador y repite.";
			return false;
		}
		uint32_t pistas = obs_source_get_audio_mixers(f) & ((1u << MAX_AUDIO_MIXES) - 1);
		if (!pistas) {
			error = "«" + n + "» no tiene ninguna pista marcada en Propiedades avanzadas de audio.";
			return false;
		}
		Canal c;
		c.nombre = n;
		c.fuente = f.Get();
		while (!(pistas >> c.pista & 1))
			c.pista++;
		c.sonido.reserve(tope_);
		nuevos.push_back(std::move(c));
	}
	{
		std::lock_guard<std::mutex> l(candado_);
		canales_ = std::move(nuevos);
		inicio_ = fin_ = 0;
	}
	// Se conecta a todas las pistas: OBS solo mezcla las que alguien escucha
	for (size_t i = 0; i < MAX_AUDIO_MIXES; i++)
		obs_add_raw_audio_callback(i, nullptr, oir, this);
	activa_ = true;
	return true;
}

void Escucha::reiniciar()
{
	std::lock_guard<std::mutex> l(candado_);
	inicio_ = fin_ = 0;
	for (auto &c : canales_) {
		c.sonido.clear();
		c.llego = false;
	}
}

void Escucha::parar()
{
	// Sin el candado puesto: OBS espera aquí a que termine `oir`, que lo necesita
	if (activa_)
		for (size_t i = 0; i < MAX_AUDIO_MIXES; i++)
			obs_remove_raw_audio_callback(i, oir, this);
	activa_ = false;
	std::lock_guard<std::mutex> l(candado_);
	canales_.clear();
}

double Escucha::segundos()
{
	std::lock_guard<std::mutex> l(candado_);
	return double(fin_ - inicio_) / 1e9;
}

std::vector<Canal> Escucha::copia(bool con_sonido)
{
	std::lock_guard<std::mutex> l(candado_);
	std::vector<Canal> r;
	for (auto &c : canales_) {
		Canal k;
		k.nombre = c.nombre;
		k.nivel = c.nivel;
		k.llego = c.llego;
		if (con_sonido)
			k.sonido = c.sonido;
		c.nivel = 0;
		r.push_back(std::move(k));
	}
	return r;
}

// Hilo de audio de OBS, justo después de mezclar: es el único momento en que se puede leer la mezcla de cada fuente
void Escucha::oir(void *param, size_t pista, struct audio_data *datos)
{
	auto *yo = static_cast<Escucha *>(param);
	std::lock_guard<std::mutex> l(yo->candado_);
	uint64_t dura = uint64_t(datos->frames) * 1000000000ULL / yo->tasa_;
	if (!yo->inicio_)
		yo->inicio_ = datos->timestamp;
	if (datos->timestamp < yo->inicio_)
		return;
	yo->fin_ = std::max(yo->fin_, datos->timestamp + dura);
	size_t lugar = size_t(std::llround(double(datos->timestamp - yo->inicio_) * yo->tasa_ / 1e9));
	if (lugar + datos->frames > yo->tope_)
		return;
	for (auto &c : yo->canales_) {
		if (c.pista != pista || obs_source_audio_pending(c.fuente))
			continue;
		// OBS deja la marca al final del bloque que acaba de mezclar; si no, lo que hay es viejo
		uint64_t marca = obs_source_get_audio_timestamp(c.fuente), fin = datos->timestamp + dura;
		if ((marca > fin ? marca - fin : fin - marca) > 1000000)
			continue;
		struct obs_source_audio_mix mezcla;
		obs_source_get_audio_mix(c.fuente, &mezcla);
		if (c.sonido.size() < lugar + datos->frames)
			c.sonido.resize(lugar + datos->frames, 0.0f);
		for (uint32_t i = 0; i < datos->frames; i++) {
			float s = 0;
			for (int b = 0; b < yo->bocas_; b++)
				if (mezcla.output[pista].data[b])
					s += mezcla.output[pista].data[b][i];
			s /= float(yo->bocas_);
			c.sonido[lugar + i] = s;
			c.nivel = std::max(c.nivel, std::fabs(s));
			if (s != 0)
				c.llego = true;
		}
	}
}
