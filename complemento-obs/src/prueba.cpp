#include "prueba.hpp"
#include "ventana.hpp"

#include <obs-frontend-api.h>
#include <obs-module.h>
#include <util/platform.h>

#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QMainWindow>
#include <QPixmap>

#include <atomic>
#include <cmath>
#include <functional>
#include <thread>

namespace {

struct Falso {
	obs_source_t *fuente = nullptr;
	std::atomic<bool> vivo{true};
	double atraso = 0;
	int timbre = 1;
	std::thread hilo;
};

float azar(uint64_t n)
{
	n = (n ^ (n >> 30)) * 0xbf58476d1ce4e5b9ULL;
	n = (n ^ (n >> 27)) * 0x94d049bb133111ebULL;
	return float(int64_t(n ^ (n >> 31))) / 9.3e18f;
}

// La sala: una palmada cada ~0.9 s, a destiempo. Todos los micrófonos oyen la misma.
float sala(int64_t muestra)
{
	if (muestra < 0)
		return 0;
	int64_t ciclo = 43200, k = muestra / ciclo;
	int64_t dentro = muestra - k * ciclo - int64_t(12000 + 9000 * azar(uint64_t(k) * 7919 + 13));
	if (dentro < 0 || dentro > 3000)
		return 0;
	return 0.5f * azar(uint64_t(muestra) * 2654435761ULL + 99) * std::exp(-float(dentro) / 380.0f);
}

void tocar(Falso *f)
{
	constexpr int N = 480;
	float bloque[N];
	uint64_t t0 = os_gettime_ns();
	for (uint64_t b = 0; f->vivo; b++) {
		uint64_t t = t0 + b * 10000000ULL;
		os_sleepto_ns(t);
		int64_t m = int64_t(double(t) * 48000 / 1e9) - int64_t(f->atraso * 48000);
		for (int i = 0; i < N; i++) {
			float s = sala(m + i);
			if (f->timbre != 1)
				s = 0.4f * s - 0.3f * sala(m + i - 3) + 0.2f * sala(m + i - 7);
			bloque[i] = s + 0.0008f * azar(uint64_t(m + i) * 31 + uint64_t(f->timbre));
		}
		struct obs_source_audio a = {};
		a.data[0] = reinterpret_cast<const uint8_t *>(bloque);
		a.frames = N;
		a.speakers = SPEAKERS_MONO;
		a.format = AUDIO_FORMAT_FLOAT_PLANAR;
		a.samples_per_sec = 48000;
		a.timestamp = t;
		obs_source_output_audio(f->fuente, &a);
	}
}

QString carpeta;
bool falla = false;

void anotar(bool ok, const QString &que)
{
	falla |= !ok;
	QFile f(carpeta + "/resultado.txt");
	if (f.open(QIODevice::Append | QIODevice::Text))
		f.write(((ok ? "BIEN  " : "MAL   ") + que + "\n").toUtf8());
	blog(LOG_INFO, "[sincronizar-microfonos] %s %s", ok ? "BIEN" : "MAL", que.toUtf8().constData());
}

void crear(const char *id, const char *nombre, obs_data_t *d)
{
	OBSSourceAutoRelease escena = obs_frontend_get_current_scene();
	OBSSourceAutoRelease f = obs_source_create(id, nombre, d, nullptr);
	if (escena && f)
		obs_scene_add(obs_scene_from_source(escena), f);
}

int desfase(const char *n)
{
	OBSSourceAutoRelease f = obs_get_source_by_name(n);
	return f ? int(std::llround(double(obs_source_get_sync_offset(f)) / 1e6)) : -1;
}

// Repite `lista` hasta que sea cierta o pasen `seg` segundos, y sigue
void cuando(std::function<bool()> lista, int seg, std::function<void(bool)> sigue)
{
	auto *t = new QTimer;
	auto veces = std::make_shared<int>(seg * 5);
	QObject::connect(t, &QTimer::timeout, t, [=] {
		bool ya = lista();
		if (!ya && --*veces > 0)
			return;
		t->stop();
		t->deleteLater();
		sigue(ya);
	});
	t->start(200);
}

} // namespace

void prueba_registrar()
{
	static struct obs_source_info i = {};
	i.id = "sincro_prueba";
	i.type = OBS_SOURCE_TYPE_INPUT;
	i.output_flags = OBS_SOURCE_AUDIO;
	i.get_name = [](void *) { return "Micrófono de prueba"; };
	i.create = [](obs_data_t *d, obs_source_t *s) -> void * {
		auto *f = new Falso;
		f->fuente = s;
		f->atraso = obs_data_get_double(d, "atraso");
		f->timbre = int(obs_data_get_int(d, "timbre"));
		f->hilo = std::thread(tocar, f);
		return f;
	};
	i.destroy = [](void *p) {
		auto *f = static_cast<Falso *>(p);
		f->vivo = false;
		f->hilo.join();
		delete f;
	};
	obs_register_source(&i);
}

void prueba_empezar(Ventana *v)
{
	carpeta = QString::fromUtf8(qgetenv("SINCRO_PRUEBA"));
	QDir().mkpath(carpeta);
	QFile::remove(carpeta + "/resultado.txt");
	anotar(true, QString("Abierto en OBS %1, Qt %2").arg(obs_get_version_string(), qVersion()));
	OBSDataAutoRelease a = obs_data_create(), b = obs_data_create(), c = obs_data_create();
	obs_data_set_double(a, "atraso", 0);
	obs_data_set_int(a, "timbre", 1);
	obs_data_set_double(b, "atraso", 0.140);
	obs_data_set_int(b, "timbre", 2);
	crear("sincro_prueba", "Temu", a);
	crear("sincro_prueba", "Hollyland", b);
	crear("color_source", "Cámara", c);
	auto foto = [v](const char *n) { v->grab().save(carpeta + "/" + n + ".png"); };
	auto fin = [v] {
		anotar(!falla, "RESULTADO");
		v->soltar();
		auto *m = static_cast<QMainWindow *>(obs_frontend_get_main_window());
		QTimer::singleShot(500, m, [m] { m->close(); });
	};
	QTimer::singleShot(3000, v, [=] {
		v->show();
		int puestos = 0;
		for (auto &f : v->filas) {
			bool mio = f.nombre == "Temu" || f.nombre == "Hollyland";
			f.marca->setChecked(mio);
			puestos += mio;
		}
		anotar(puestos == 2, "La ventana lista los dos micrófonos");
		v->camara->setCurrentIndex(v->camara->findData("Cámara"));
		v->labios->setCurrentIndex(v->labios->findData("Temu"));
		foto("1-lista");
		v->boton->click();
		QTimer::singleShot(3000, v, [=] { foto("2-escuchando"); });
		cuando([=] { return v->logrado || v->estado == Ventana::QUIETO; }, 35, [=](bool) {
			cuando([=] { return v->estado != Ventana::ESPERANDO; }, 5, [=](bool) {
			int t = desfase("Temu"), h = desfase("Hollyland");
			// OBS corre a veces una fuente un bloque (21 ms), para cualquiera de los dos lados
			anotar(v->logrado && t >= 115 && t <= 185 && h == 0,
			       QString("Hollyland llega 140 ms tarde: Temu espera %1 ms, Hollyland %2 ms").arg(t).arg(h));
			anotar(std::abs(v->espera->value() - t) <= 1, QString("La imagen espera %1 ms").arg(v->espera->value()));
			OBSSourceAutoRelease cam = obs_get_source_by_name("Cámara");
			anotar(cam && obs_source_filter_count(cam) == 1, "La cámara quedó con el filtro de espera");
			foto("3-aplicado");
			cuando([=] { return v->estado == Ventana::QUIETO; }, 35, [=](bool) {
				anotar(v->comprobado, "Segunda escucha: " + v->mensaje->text());
				foto("4-comprobado");
				v->deshacer->click();
				OBSSourceAutoRelease cam2 = obs_get_source_by_name("Cámara");
				anotar(desfase("Temu") == 0 && cam2 && obs_source_filter_count(cam2) == 0, "Deshacer devuelve todo");
				OBSSourceAutoRelease h2 = obs_get_source_by_name("Hollyland");
				obs_source_set_muted(h2, true);
				v->boton->click();
				anotar(v->estado == Ventana::QUIETO && !v->logrado, "Avisa si está en silencio: " + v->mensaje->text());
				fin();
			});
			});
		});
	});
}
