// Mide cuánto se atrasa un micrófono frente a otro a partir de unas palmadas. No depende de OBS.
#pragma once
#include <string>
#include <vector>

namespace medir {

constexpr double MAXIMO = 0.7; // segundos de diferencia que se buscan
constexpr int MINIMO = 3;      // palmadas que deben coincidir para fiarse

// Momentos (segundos) en que empieza cada palmada
std::vector<double> palmadas(const std::vector<float> &x, int tasa);

struct Medida {
	bool ok = false;
	double atraso = 0;      // segundos; positivo: `otro` suena después que `ref`
	double dispersion = 0;  // cuánto varía de una palmada a otra
	int coinciden = 0;
	bool mismo = false;     // parece el mismo micrófono entrando dos veces
	std::string motivo;     // si ok es falso
};

Medida comparar(const std::vector<float> &ref, const std::vector<float> &otro, int tasa);

// Ajustes nuevos (ms) para que todos suenen juntos: conserva el menor ajuste que ya había, para no sumar espera en cada uso.
// `atraso[i]` se mide con los ajustes actuales puestos.
std::vector<double> repartir(const std::vector<double> &actual_ms, const std::vector<double> &atraso_ms);

} // namespace medir
