// Pruebas de la medición con palmadas simuladas. Uso: c++ -std=c++17 -O2 pruebas/medir.cpp src/medir.cpp -o medir && ./medir
#include "../src/medir.hpp"

#include <cmath>
#include <cstdio>
#include <random>

using Senal = std::vector<float>;
static int fallas = 0;
static void revisar(bool ok, const char *que, double v = 0)
{
	printf("%s  %s (%.2f)\n", ok ? "BIEN" : "MAL ", que, v);
	fallas += !ok;
}

struct Mic {
	double atraso = 0, volumen = 1, ruido = 0.001, eco = 0, zumbido = 0;
	int timbre = 1; // cada micrófono colorea distinto
	double deriva = 0;
	bool voz = false;
};

static Senal grabar(const std::vector<double> &golpes, Mic m, int tasa, double dura = 9)
{
	std::mt19937 azar(1000 + m.timbre);
	std::normal_distribution<float> g(0, 1);
	Senal x(size_t(dura * tasa));
	for (auto &v : x)
		v = float(m.ruido) * g(azar);
	for (size_t i = 0; i < x.size(); i++) {
		x[i] += float(m.zumbido * std::sin(2 * M_PI * 60 * i / tasa));
		if (m.voz) // vocal con sílabas, por debajo de las palmadas
			x[i] += float(0.05 * std::max(0.0, std::sin(2 * M_PI * 2.3 * i / tasa)) * std::sin(2 * M_PI * 180 * i / tasa));
	}
	std::mt19937 comun(7); // el golpe es el mismo en la sala para todos
	int k = 0;
	for (double t : golpes) {
		size_t n = size_t(0.06 * tasa);
		Senal p(n);
		for (size_t i = 0; i < n; i++)
			p[i] = g(comun) * std::exp(-double(i) / (0.008 * tasa));
		Senal q(n);
		for (size_t i = 0; i < n; i++)
			q[i] = m.timbre == 1 ? p[i] : 0.6f * p[i] - 0.5f * (i > 2 ? p[i - 3] : 0) + 0.35f * (i > 6 ? p[i - 7] : 0);
		for (int e = 0; e < (m.eco > 0 ? 3 : 1); e++) {
			long ini = std::lround((t + m.atraso + m.deriva * k + 0.031 * e) * tasa);
			for (size_t i = 0; i < n; i++)
				if (ini + long(i) >= 0 && ini + i < x.size())
					x[ini + i] += float(0.3 * m.volumen * std::pow(m.eco, e)) * q[i];
		}
		k++;
	}
	return x;
}

int main()
{
	const std::vector<double> golpes = {1.2, 2.31, 3.05, 4.4, 5.27};
	for (int tasa : {44100, 48000})
		for (double d : {0.0, 0.008, 0.045, 0.14, 0.33, 0.62, -0.21}) {
			Mic b;
			b.atraso = d;
			b.timbre = 2;
			b.volumen = 0.3;
			b.ruido = 0.004;
			auto m = medir::comparar(grabar(golpes, {}, tasa), grabar(golpes, b, tasa), tasa);
			char s[80];
			snprintf(s, sizeof s, "%d Hz, atraso de %.0f ms", tasa, d * 1000);
			revisar(m.ok && std::fabs(m.atraso - d) < 0.0015 && !m.mismo, s, m.atraso * 1000);
		}
	Mic b;
	b.atraso = 0.12;
	b.timbre = 2;
	b.eco = 0.5;
	b.zumbido = 0.03;
	b.voz = true;
	auto m = medir::comparar(grabar(golpes, {}, 48000), grabar(golpes, b, 48000), 48000);
	revisar(m.ok && std::fabs(m.atraso - 0.12) < 0.003, "Con eco de sala, zumbido y voz", m.atraso * 1000);

	Mic igual;
	igual.atraso = 0.09;
	igual.volumen = 0.5;
	igual.ruido = 0.0011;
	m = medir::comparar(grabar(golpes, {}, 48000), grabar(golpes, igual, 48000), 48000);
	revisar(m.ok && m.mismo, "Reconoce el mismo micrófono dos veces", m.atraso * 1000);

	Mic mudo;
	mudo.volumen = 0;
	mudo.timbre = 2;
	m = medir::comparar(grabar(golpes, {}, 48000), grabar(golpes, mudo, 48000), 48000);
	revisar(!m.ok, "Un micrófono sin palmadas no se ajusta");
	m = medir::comparar(grabar(golpes, {}, 48000), grabar({0.7, 1.9, 3.6, 4.1, 6.6}, b, 48000), 48000);
	revisar(!m.ok, "Ruidos distintos en cada uno no se ajustan", m.coinciden);
	Mic baila = b;
	baila.deriva = 0.03;
	m = medir::comparar(grabar(golpes, {}, 48000), grabar(golpes, baila, 48000), 48000);
	revisar(!m.ok, "Un atraso que cambia no se ajusta", m.dispersion * 1000);
	Mic lejos;
	lejos.atraso = 0.25;
	lejos.timbre = 2;
	m = medir::comparar(grabar({1, 1.5, 2, 2.5, 3}, {}, 48000), grabar({1, 1.5, 2, 2.5, 3}, lejos, 48000), 48000);
	revisar(!m.ok || std::fabs(m.atraso - 0.25) < 0.003, "Palmadas a ritmo exacto: acierta o no toca", m.atraso * 1000);
	Mic solo_voz;
	solo_voz.volumen = 0;
	solo_voz.voz = true;
	revisar(medir::palmadas(grabar(golpes, solo_voz, 48000), 48000).empty(), "La voz no cuenta como palmada");

	auto r = medir::repartir({0, 0}, {0, 140});
	revisar(r[0] == 140 && r[1] == 0, "El rápido espera al lento", r[0]);
	r = medir::repartir({140, 0}, {0, -50}); // el lento mejoró 50 ms
	revisar(r[0] == 90 && r[1] == 0, "Repetir no va sumando espera", r[0]);
	r = medir::repartir({30, 30, 30}, {0, 20, 75});
	revisar(r[0] == 105 && r[1] == 85 && r[2] == 30, "Tres micrófonos", r[0]);
	printf("%s\n", fallas ? "RESULTADO: hay fallas" : "RESULTADO: todo bien");
	return fallas != 0;
}
