// Graba lo que OBS mezcla de cada fuente, ya con su desfase de sincronización puesto.
#pragma once
#include <obs.hpp>

#include <mutex>
#include <string>
#include <vector>

struct Canal {
	std::string nombre;
	OBSSource fuente;
	size_t pista = 0;             // pista de OBS de la que se lee
	std::vector<float> sonido;    // mono, alineado con los demás
	float nivel = 0;              // pico desde la última lectura
	bool llego = false;
};

class Escucha {
public:
	~Escucha() { parar(); }
	bool empezar(const std::vector<std::string> &nombres, std::string &error);
	void reiniciar(); // olvida lo grabado y sigue
	void parar();
	bool activa() const { return activa_; }
	int tasa() const { return tasa_; }
	double segundos();
	std::vector<Canal> copia(bool con_sonido);

private:
	static void oir(void *param, size_t pista, struct audio_data *datos);
	std::mutex candado_;
	std::vector<Canal> canales_;
	uint64_t inicio_ = 0, fin_ = 0;
	size_t tope_ = 0;
	int tasa_ = 48000, bocas_ = 2;
	bool activa_ = false;
};
