#include "medir.hpp"

#include <algorithm>
#include <cmath>

namespace medir {
namespace {

using Senal = std::vector<float>;

constexpr double PASO = 0.002; // resolución para encontrar las palmadas

// Quita los graves: ahí viven el zumbido y el ruido de sala, y una palmada es sobre todo aguda
Senal agudos(const Senal &x)
{
	Senal y(x.size());
	for (size_t i = 1; i < x.size(); i++)
		y[i] = x[i] - x[i - 1];
	return y;
}

double mediana(std::vector<double> v)
{
	if (v.empty())
		return 0;
	size_t m = v.size() / 2;
	std::nth_element(v.begin(), v.begin() + m, v.end());
	return v[m];
}

// Forma del golpe alrededor de t: volumen de los agudos suavizado, una muestra por `salto`
std::vector<double> forma(const Senal &y, int tasa, double t, double antes, double dura, int salto)
{
	long ini = std::lround((t - antes) * tasa);
	size_t n = size_t(dura * tasa / salto);
	std::vector<double> e(n);
	for (size_t i = 0; i < n; i++) {
		double s = 0;
		for (int k = 0; k < salto; k++) {
			long j = ini + long(i) * salto + k;
			if (j >= 0 && j < long(y.size()))
				s += double(y[j]) * y[j];
		}
		e[i] = std::sqrt(s / salto);
	}
	return e;
}

double parecido(const std::vector<double> &a, const std::vector<double> &b, int d)
{
	double ab = 0, aa = 0, bb = 0, ma = 0, mb = 0;
	int n = 0;
	for (int i = 0; i < int(a.size()); i++) {
		int j = i + d;
		if (j < 0 || j >= int(b.size()))
			continue;
		ma += a[i];
		mb += b[j];
		n++;
	}
	if (n < 8)
		return 0;
	ma /= n;
	mb /= n;
	for (int i = 0; i < int(a.size()); i++) {
		int j = i + d;
		if (j < 0 || j >= int(b.size()))
			continue;
		ab += (a[i] - ma) * (b[j] - mb);
		aa += (a[i] - ma) * (a[i] - ma);
		bb += (b[j] - mb) * (b[j] - mb);
	}
	return aa > 0 && bb > 0 ? ab / std::sqrt(aa * bb) : 0;
}

// Diferencia fina entre dos golpes que ya se sabe que son el mismo
double afinar(const Senal &a, const Senal &b, int tasa, double ta, double tb)
{
	int salto = std::max(1, tasa / 8000);
	double paso = double(salto) / tasa;
	auto fa = forma(a, tasa, ta, 0.012, 0.05, salto), fb = forma(b, tasa, tb, 0.012, 0.05, salto);
	int m = int(0.010 / paso), mejor = 0;
	double alto = -2;
	for (int d = -m; d <= m; d++) {
		double p = parecido(fa, fb, d);
		if (p > alto) {
			alto = p;
			mejor = d;
		}
	}
	return tb - ta + mejor * paso;
}

// ¿Es la misma onda, no solo el mismo golpe? Dos micrófonos distintos nunca coinciden casi exacto.
double onda(const Senal &a, const Senal &b, int tasa, double ta, double atraso)
{
	int n = int(0.03 * tasa), m = int(0.002 * tasa);
	long ia = std::lround((ta - 0.003) * tasa), ib = std::lround((ta - 0.003 + atraso) * tasa);
	double alto = 0;
	for (int d = -m; d <= m; d++) {
		double ab = 0, aa = 0, bb = 0;
		for (int i = 0; i < n; i++) {
			long p = ia + i, q = ib + i + d;
			if (p < 0 || q < 0 || p >= long(a.size()) || q >= long(b.size()))
				continue;
			ab += double(a[p]) * b[q];
			aa += double(a[p]) * a[p];
			bb += double(b[q]) * b[q];
		}
		if (aa > 0 && bb > 0)
			alto = std::max(alto, std::fabs(ab) / std::sqrt(aa * bb));
	}
	return alto;
}

struct Candidato {
	double centro = 0, ancho = 0;
	std::vector<std::pair<double, double>> pares;
};

// Palmadas de `a` que tienen pareja en `b` si `b` va atrasado `d`
Candidato emparejar(const std::vector<double> &a, const std::vector<double> &b, double d)
{
	Candidato c;
	std::vector<double> difs;
	for (double t : a) {
		double mejor = 0.012, tb = -1;
		for (double u : b)
			if (std::fabs(u - t - d) < mejor) {
				mejor = std::fabs(u - t - d);
				tb = u;
			}
		if (tb >= 0) {
			c.pares.push_back({t, tb});
			difs.push_back(tb - t);
		}
	}
	c.centro = mediana(difs);
	for (double &x : difs)
		x = std::fabs(x - c.centro);
	c.ancho = mediana(difs);
	return c;
}

} // namespace

std::vector<double> palmadas(const Senal &x, int tasa)
{
	std::vector<double> t;
	Senal y = agudos(x);
	size_t n = size_t(PASO * tasa);
	if (!n || y.size() < n * 50)
		return t;
	std::vector<double> e;
	for (size_t i = 0; i + n <= y.size(); i += n) {
		double s = 0;
		for (size_t k = 0; k < n; k++)
			s += double(y[i + k]) * y[i + k];
		e.push_back(std::sqrt(s / n));
	}
	// Los tramos en silencio absoluto (antes de que llegue sonido) no cuentan como ruido de fondo
	std::vector<double> vivos;
	double alto = 0;
	for (double v : e) {
		if (v > 1e-7)
			vivos.push_back(v);
		alto = std::max(alto, v);
	}
	double fondo = mediana(vivos), umbral = std::max({fondo * 8, alto * 0.12, 0.0015});
	double ultimo = -1;
	for (size_t i = 0; i < e.size(); i++) {
		if (e[i] < umbral)
			continue;
		double ahora = i * PASO;
		// Golpe seco: poco antes no había casi nada. La voz sube despacio.
		double antes = 0;
		for (size_t k = i >= 15 ? i - 15 : 0; k + 5 < i; k++)
			antes = std::max(antes, e[k]);
		double pico = 0;
		for (size_t k = i; k < std::min(e.size(), i + 8); k++)
			pico = std::max(pico, e[k]);
		if ((ultimo < 0 || ahora - ultimo > 0.18) && pico > antes * 5) {
			t.push_back(ahora);
			ultimo = ahora;
		} else if (ultimo >= 0 && ahora - ultimo <= 0.18)
			continue;
	}
	return t;
}

Medida comparar(const Senal &ref, const Senal &otro, int tasa)
{
	Medida m;
	auto a = palmadas(ref, tasa), b = palmadas(otro, tasa);
	if (int(a.size()) < MINIMO || int(b.size()) < MINIMO) {
		m.motivo = "no se oyeron suficientes palmadas";
		return m;
	}
	std::vector<Candidato> todos;
	for (double t : a)
		for (double u : b)
			if (std::fabs(u - t) <= MAXIMO)
				todos.push_back(emparejar(a, b, u - t));
	const Candidato *mejor = nullptr;
	for (auto &c : todos)
		if (!mejor || c.pares.size() > mejor->pares.size() ||
		    (c.pares.size() == mejor->pares.size() && c.ancho < mejor->ancho))
			mejor = &c;
	int necesarias = std::max(MINIMO, int(std::ceil(0.6 * std::min(a.size(), b.size()))));
	if (!mejor || int(mejor->pares.size()) < necesarias) {
		m.motivo = "las palmadas no coinciden entre los micrófonos";
		return m;
	}
	for (auto &c : todos)
		if (std::fabs(c.centro - mejor->centro) > 0.03 && c.pares.size() >= mejor->pares.size()) {
			m.motivo = "las palmadas fueron demasiado parejas; dalas con pausas desiguales";
			return m;
		}
	Senal ya = agudos(ref), yb = agudos(otro);
	std::vector<double> difs, ondas;
	for (auto &p : mejor->pares)
		difs.push_back(afinar(ya, yb, tasa, p.first, p.second));
	m.atraso = mediana(difs);
	for (auto &p : mejor->pares)
		ondas.push_back(onda(ya, yb, tasa, p.first, m.atraso));
	m.mismo = mediana(ondas) > 0.97;
	for (double &x : difs)
		x = std::fabs(x - m.atraso);
	m.dispersion = mediana(difs);
	m.coinciden = int(mejor->pares.size());
	if (m.dispersion > 0.006) {
		m.motivo = "el atraso cambia de una palmada a otra";
		return m;
	}
	m.ok = true;
	return m;
}

std::vector<double> repartir(const std::vector<double> &actual, const std::vector<double> &atraso)
{
	std::vector<double> r;
	if (actual.empty())
		return r;
	// Cada uno debe quedar en (ajuste - atraso) más una espera común
	double menor = *std::min_element(actual.begin(), actual.end()), base = 1e18;
	for (size_t i = 0; i < actual.size(); i++) {
		r.push_back(actual[i] - atraso[i]);
		base = std::min(base, r.back());
	}
	for (double &x : r)
		x = std::round(x - base + menor);
	return r;
}

} // namespace medir
