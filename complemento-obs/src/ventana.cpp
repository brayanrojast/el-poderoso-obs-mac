#include "ventana.hpp"
#include "medir.hpp"

#include <obs-frontend-api.h>

#include <QGridLayout>
#include <QGroupBox>
#include <QHBoxLayout>
#include <QScrollArea>

#include <algorithm>
#include <cmath>

namespace {
constexpr int PALMADAS = 5, PALMADAS_PRUEBA = 3;
constexpr double LIMITE = 25; // segundos de escucha
constexpr double RECIENTE = 8; // segundos que se comparan
constexpr int IGUALES = 3;    // ms que no se notan ni vale la pena tocar
const char *FILTRO = "Sincronizar micrófonos: espera de la imagen";
const char *VERDE = "#3fb970", *ROJO = "#f0705a", *AMARILLO = "#e8b64c";

QString q(const std::string &s)
{
	return QString::fromStdString(s);
}

int desfase(const std::string &nombre)
{
	OBSSourceAutoRelease f = obs_get_source_by_name(nombre.c_str());
	return f ? int(std::llround(double(obs_source_get_sync_offset(f)) / 1e6)) : 0;
}

// OBS no aplica al sonido en marcha un desfase que pasa de 0 a otro valor (`last_sync_offset` en obs-source.c): solo lo hace
// en el cambio siguiente. Por eso, desde 0 se pasa primero por 1 ms y se espera a que llegue sonido con ese valor.
void poner_desfases(QObject *dueno, const std::map<std::string, int> &valores)
{
	std::map<std::string, int> luego;
	for (auto &[n, ms] : valores) {
		OBSSourceAutoRelease f = obs_get_source_by_name(n.c_str());
		if (!f)
			continue;
		bool desde_cero = ms && !obs_source_get_sync_offset(f);
		obs_source_set_sync_offset(f, int64_t(desde_cero ? 1 : ms) * 1000000);
		if (desde_cero)
			luego[n] = ms;
	}
	if (!luego.empty())
		QTimer::singleShot(400, dueno, [luego] {
			for (auto &[n, ms] : luego) {
				OBSSourceAutoRelease f = obs_get_source_by_name(n.c_str());
				if (f)
					obs_source_set_sync_offset(f, int64_t(ms) * 1000000);
			}
			obs_frontend_save();
		});
}

int espera_de(const std::string &camara)
{
	OBSSourceAutoRelease f = obs_get_source_by_name(camara.c_str());
	OBSSourceAutoRelease filtro = f ? obs_source_get_filter_by_name(f, FILTRO) : nullptr;
	if (!filtro)
		return 0;
	OBSDataAutoRelease d = obs_source_get_settings(filtro);
	return int(obs_data_get_int(d, "delay_ms"));
}

struct Fuentes {
	std::vector<std::pair<std::string, bool>> audio; // nombre, es micrófono
	std::vector<std::string> video;
};

bool juntar(void *param, obs_source_t *f)
{
	auto *r = static_cast<Fuentes *>(param);
	const char *n = obs_source_get_name(f), *id = obs_source_get_unversioned_id(f);
	uint32_t b = obs_source_get_output_flags(f);
	if (!n || !*n || !id)
		return true;
	std::string tipo = id;
	if (b & OBS_SOURCE_AUDIO)
		r->audio.push_back({n, tipo.find("input_capture") != std::string::npos || tipo == "sincro_prueba"});
	if (b & OBS_SOURCE_VIDEO)
		r->video.push_back(n);
	return true;
}
} // namespace

Ventana::Ventana(QWidget *padre) : QDialog(padre)
{
	setWindowTitle("Sincronizar micrófonos");
	setMinimumWidth(560);
	auto *v = new QVBoxLayout(this);
	v->setSpacing(12);

	auto *guia = new QLabel("<b>1.</b> Marca los micrófonos que se usan a la vez y ponlos juntos.<br>"
				"<b>2.</b> Toca Escuchar y da 5 palmadas fuertes, con pausas desiguales.<br>"
				"<b>3.</b> El más rápido queda esperando al más lento, y suenan juntos.");
	guia->setWordWrap(true);
	v->addWidget(guia);

	auto *caja = new QWidget;
	lista_ = new QVBoxLayout(caja);
	lista_->setContentsMargins(6, 6, 6, 6);
	auto *rollo = new QScrollArea;
	rollo->setWidget(caja);
	rollo->setWidgetResizable(true);
	rollo->setMinimumHeight(150);
	v->addWidget(rollo, 1);

	auto *botones = new QHBoxLayout;
	boton = new QPushButton("Escuchar");
	boton->setMinimumHeight(36);
	boton->setDefault(true);
	aplicar = new QPushButton("Aplicar ahora");
	aplicar->setMinimumHeight(36);
	aplicar->hide();
	deshacer = new QPushButton("Deshacer");
	deshacer->setMinimumHeight(36);
	deshacer->setEnabled(false);
	botones->addWidget(boton, 2);
	botones->addWidget(aplicar, 2);
	botones->addWidget(deshacer, 1);
	v->addLayout(botones);

	mensaje = new QLabel;
	mensaje->setWordWrap(true);
	mensaje->setMinimumHeight(56);
	mensaje->setAlignment(Qt::AlignTop | Qt::AlignLeft);
	v->addWidget(mensaje);

	auto *grupo = new QGroupBox("Labios (opcional)");
	auto *g = new QGridLayout(grupo);
	camara = new QComboBox;
	labios = new QComboBox;
	espera = new QSpinBox;
	espera->setRange(0, 500);
	espera->setSuffix(" ms");
	g->addWidget(new QLabel("Cámara"), 0, 0);
	g->addWidget(camara, 0, 1);
	g->addWidget(new QLabel("Antes, los labios iban bien con"), 1, 0);
	g->addWidget(labios, 1, 1);
	g->addWidget(new QLabel("La imagen espera"), 2, 0);
	g->addWidget(espera, 2, 1);
	g->setColumnStretch(1, 1);
	auto *nota = new QLabel("Si el sonido va detrás de los labios, sube la espera. Si va adelante, bájala.");
	nota->setWordWrap(true);
	g->addWidget(nota, 3, 0, 1, 2);
	v->addWidget(grupo);

	connect(boton, &QPushButton::clicked, this, [this] { pulsar(); });
	connect(aplicar, &QPushButton::clicked, this, [this] { poner(); });
	connect(deshacer, &QPushButton::clicked, this, [this] {
		escucha_.parar();
		reloj_.stop();
		poner_desfases(this, antes_);
		std::string c = camara->currentData().toString().toStdString();
		if (!c.empty() && imagen_antes_.count(c))
			espera->setValue(imagen_antes_[c]);
		nuevos_.clear();
		deshacer->setEnabled(false);
		terminar("Todo volvió a como estaba.", false);
	});
	connect(camara, qOverload<int>(&QComboBox::currentIndexChanged), this, [this] {
		if (llenando_)
			return;
		std::string c = camara->currentData().toString().toStdString();
		espera->setEnabled(!c.empty());
		llenando_ = true;
		espera->setValue(c.empty() ? 0 : espera_de(c));
		llenando_ = false;
		proponer_imagen();
	});
	connect(labios, qOverload<int>(&QComboBox::currentIndexChanged), this, [this] {
		if (!llenando_)
			proponer_imagen();
	});
	connect(espera, qOverload<int>(&QSpinBox::valueChanged), this, [this] {
		if (!llenando_)
			imagen();
	});
	connect(&reloj_, &QTimer::timeout, this, [this] { latido(); });
	espera->setEnabled(false);
}

void Ventana::showEvent(QShowEvent *e)
{
	refrescar();
	QDialog::showEvent(e);
}

void Ventana::hideEvent(QHideEvent *e)
{
	if (estado != QUIETO)
		terminar("", false);
	QDialog::hideEvent(e);
}

void Ventana::soltar()
{
	reloj_.stop();
	escucha_.parar();
	estado = QUIETO;
	antes_.clear();
	nuevos_.clear();
	imagen_antes_.clear();
	aplicar->hide();
	deshacer->setEnabled(false);
	hide();
}

void Ventana::refrescar()
{
	if (estado != QUIETO)
		return;
	std::map<std::string, bool> marcadas;
	for (auto &f : filas)
		marcadas[f.nombre] = f.marca->isChecked();
	filas.clear();
	while (QLayoutItem *i = lista_->takeAt(0)) {
		delete i->widget();
		delete i;
	}
	Fuentes todas;
	obs_enum_sources(juntar, &todas);
	std::stable_sort(todas.audio.begin(), todas.audio.end(), [](auto &a, auto &b) { return a.second > b.second; });
	llenando_ = true;
	QString c = camara->currentData().toString(), l = labios->currentData().toString();
	camara->clear();
	labios->clear();
	camara->addItem("No tocar la imagen", "");
	labios->addItem("No sé", "");
	for (auto &[n, mic] : todas.audio) {
		auto *w = new QWidget;
		auto *h = new QHBoxLayout(w);
		h->setContentsMargins(0, 2, 0, 2);
		Fila f;
		f.nombre = n;
		f.marca = new QCheckBox(q(n).replace("&", "&&"));
		f.marca->setChecked(marcadas.count(n) ? marcadas[n] : mic);
		f.nivel = new QProgressBar;
		f.nivel->setRange(0, 60);
		f.nivel->setValue(0);
		f.nivel->setTextVisible(false);
		f.nivel->setFixedSize(110, 10);
		f.cuenta = new QLabel;
		f.cuenta->setFixedWidth(70);
		f.ajuste = new QLabel;
		f.ajuste->setFixedWidth(115);
		f.ajuste->setAlignment(Qt::AlignRight | Qt::AlignVCenter);
		h->addWidget(f.marca, 1);
		h->addWidget(f.nivel);
		h->addWidget(f.cuenta);
		h->addWidget(f.ajuste);
		lista_->addWidget(w);
		filas.push_back(f);
		labios->addItem(q(n), q(n));
	}
	if (todas.audio.empty())
		lista_->addWidget(new QLabel("No hay fuentes de sonido en OBS. Agrega los micrófonos y vuelve a abrir esta ventana."));
	lista_->addStretch(1);
	for (auto &n : todas.video)
		camara->addItem(q(n), q(n));
	camara->setCurrentIndex(std::max(0, camara->findData(c)));
	labios->setCurrentIndex(std::max(0, labios->findData(l)));
	std::string cam = camara->currentData().toString().toStdString();
	espera->setEnabled(!cam.empty());
	espera->setValue(cam.empty() ? 0 : espera_de(cam));
	llenando_ = false;
	ajustes();
}

void Ventana::ajustes()
{
	for (auto &f : filas) {
		int ms = desfase(f.nombre);
		f.ajuste->setText(ms ? QString("espera %1 ms").arg(ms) : "sin espera");
	}
}

void Ventana::decir(const QString &texto, const char *color)
{
	mensaje->setStyleSheet(color ? QString("font-weight:600;color:%1").arg(color) : QString("font-weight:600"));
	mensaje->setText(texto);
}

bool Ventana::al_aire() const
{
	return obs_frontend_streaming_active() || obs_frontend_recording_active();
}

void Ventana::pulsar()
{
	if (estado != QUIETO) {
		bool ya = estado == ESPERANDO || estado == COMPROBANDO;
		terminar(ya ? "Quedó aplicado, sin comprobar." : "Escucha detenida. No se cambió nada.", ya);
		return;
	}
	aplicar->hide();
	logrado = comprobado = false;
	std::vector<std::string> n;
	for (auto &f : filas) {
		f.cuenta->clear();
		if (f.marca->isChecked())
			n.push_back(f.nombre);
	}
	if (n.size() < 2)
		return decir("Marca al menos dos micrófonos.", AMARILLO);
	std::string error;
	if (!escucha_.empezar(n, error))
		return decir(q(error), ROJO);
	estado = OYENDO;
	afinadas_ = 0;
	for (auto &f : filas)
		f.marca->setEnabled(false);
	boton->setText("Parar");
	decir("Escuchando… da 5 palmadas fuertes.");
	vueltas_ = 0;
	reloj_.start(100);
}

void Ventana::terminar(const QString &texto, bool bien)
{
	reloj_.stop();
	escucha_.parar();
	estado = QUIETO;
	boton->setText("Escuchar");
	for (auto &f : filas) {
		f.marca->setEnabled(true);
		f.nivel->setValue(0);
	}
	decir(texto, bien ? VERDE : nullptr);
	ajustes();
}

void Ventana::latido()
{
	vueltas_++;
	if (estado == ESPERANDO) { // el cambio de desfase tarda un momento en asentarse
		if (vueltas_ > 15) {
			escucha_.reiniciar();
			estado = COMPROBANDO;
			ajustes();
			decir("Aplicado. Da 3 palmadas más para comprobar.", VERDE);
		}
		return;
	}
	bool contar = vueltas_ % 3 == 0;
	double van = escucha_.segundos();
	int meta = estado == COMPROBANDO ? PALMADAS_PRUEBA : PALMADAS;
	bool todos = contar;
	for (auto &c : escucha_.copia(contar)) {
		for (auto &f : filas) {
			if (f.nombre != c.nombre)
				continue;
			f.nivel->setValue(c.nivel > 0 ? std::clamp(int(60 + 20 * std::log10(c.nivel)), 0, 60) : 0);
			if (!contar)
				continue;
			auto p = medir::palmadas(c.sonido, escucha_.tasa());
			f.cuenta->setText(QString("%1 de %2").arg(std::min(int(p.size()), meta)).arg(meta));
			// Un segundo de margen: esa palmada debe haber llegado también al más atrasado
			if (int(p.size()) < meta || van - p[size_t(meta) - 1] < medir::MAXIMO + 0.3)
				todos = false;
		}
	}
	if (todos)
		evaluar(true);
	else if (van > LIMITE || vueltas_ > (LIMITE + 5) * 10)
		evaluar(false);
}

void Ventana::evaluar(bool a_tiempo)
{
	auto canales = escucha_.copia(true);
	int tasa = escucha_.tasa();
	bool prueba = estado == COMPROBANDO;
	// Solo lo más reciente: si OBS corrió un micrófono a mitad de la escucha, las palmadas viejas ya no valen
	size_t largo = 0, cabe = size_t(RECIENTE * tasa);
	for (auto &c : canales)
		largo = std::max(largo, c.sonido.size());
	for (auto &c : canales) {
		c.sonido.resize(largo, 0.0f);
		if (largo > cabe)
			c.sonido.erase(c.sonido.begin(), c.sonido.end() - long(cabe));
	}
	auto fallo = [&](const QString &t) {
		if (a_tiempo) { // todavía puede salir bien
			decir("Aún no cuadran. Sigue dando palmadas, con pausas desiguales…", AMARILLO);
			return;
		}
		if (prueba) {
			terminar("Quedó aplicado, pero no se pudo comprobar: " + t + ".", true);
			return;
		}
		terminar("No se cambió nada: " + t + ".", false);
		decir(mensaje->text(), ROJO);
	};
	size_t ref = 0, mas = 0;
	for (size_t i = 0; i < canales.size(); i++) {
		size_t n = medir::palmadas(canales[i].sonido, tasa).size();
		if (!canales[i].llego)
			return fallo("no llega sonido de «" + q(canales[i].nombre) + "»");
		if (n < size_t(medir::MINIMO))
			return fallo("en «" + q(canales[i].nombre) + "» se oyeron muy pocas palmadas. Da palmadas más fuertes y más cerca");
		if (n > mas) {
			mas = n;
			ref = i;
		}
	}
	std::vector<double> actual, atraso;
	QString doble;
	for (size_t i = 0; i < canales.size(); i++) {
		actual.push_back(desfase(canales[i].nombre));
		if (i == ref) {
			atraso.push_back(0);
			continue;
		}
		auto m = medir::comparar(canales[ref].sonido, canales[i].sonido, tasa);
		if (!m.ok)
			return fallo("entre «" + q(canales[ref].nombre) + "» y «" + q(canales[i].nombre) + "», " + q(m.motivo));
		atraso.push_back(m.atraso * 1000);
		if (m.mismo)
			doble = "<br>Ojo: «" + q(canales[ref].nombre) + "» y «" + q(canales[i].nombre) +
				"» parecen el mismo micrófono entrando dos veces. Silencia uno.";
	}
	for (size_t i = 0; i < canales.size(); i++)
		blog(LOG_INFO, "[sincronizar-microfonos] %s «%s»: desfase %.0f ms, llega %.1f ms después", prueba ? "comprobación" : "medida",
		     canales[i].nombre.c_str(), actual[i], atraso[i]);
	double menor = *std::min_element(atraso.begin(), atraso.end()), mayor = *std::max_element(atraso.begin(), atraso.end());
	int dif = int(std::lround(mayor - menor));
	if (prueba) {
		// Un micrófono que llega muy justo queda corrido un bloque de OBS (21 ms) que no se ve hasta aplicar: se corrige aquí
		if (dif > 5 && afinadas_ < 2) {
			afinadas_++;
			auto r = medir::repartir(actual, atraso);
			for (size_t i = 0; i < canales.size(); i++)
				nuevos_[canales[i].nombre] = int(r[i]);
			decir(QString("Afinando los últimos %1 ms…").arg(dif), VERDE);
			return poner();
		}
		comprobado = dif <= 10;
		if (comprobado)
			terminar(QString("Listo y comprobado: suenan juntos (diferencia de %1 ms).").arg(dif) + doble, true);
		else {
			terminar(QString("Aplicado, pero todavía hay %1 ms de diferencia. Repite la escucha.").arg(dif) + doble, false);
			decir(mensaje->text(), AMARILLO);
		}
		return;
	}
	if (dif <= IGUALES) {
		logrado = comprobado = true;
		return terminar(QString("Ya suenan juntos: hay %1 ms de diferencia. No hizo falta cambiar nada.").arg(dif) + doble, true);
	}
	auto r = medir::repartir(actual, atraso);
	size_t lento = size_t(std::max_element(atraso.begin(), atraso.end()) - atraso.begin());
	nuevos_.clear();
	antes_.clear();
	for (size_t i = 0; i < canales.size(); i++) {
		antes_[canales[i].nombre] = int(actual[i]);
		nuevos_[canales[i].nombre] = int(r[i]);
	}
	QString t = "«" + q(canales[lento].nombre) + QString("» llega %1 ms tarde.").arg(dif) + doble;
	if (al_aire()) {
		terminar(t + "<br>Estás al aire o grabando: al aplicar puede sonar un salto corto.", false);
		decir(mensaje->text(), AMARILLO);
		aplicar->show();
		return;
	}
	decir(t, VERDE);
	poner();
}

void Ventana::poner()
{
	aplicar->hide();
	if (!afinadas_)
		imagen_antes_.clear();
	for (int i = 1; i < camara->count(); i++) {
		std::string c = camara->itemData(i).toString().toStdString();
		imagen_antes_.emplace(c, espera_de(c));
	}
	std::vector<std::string> n;
	for (auto &[nombre, ms] : nuevos_) {
		(void)ms;
		n.push_back(nombre);
	}
	poner_desfases(this, nuevos_);
	logrado = true;
	deshacer->setEnabled(true);
	proponer_imagen();
	ajustes();
	obs_frontend_save();
	std::string error;
	if (!escucha_.activa() && !escucha_.empezar(n, error))
		return terminar("Quedó aplicado, pero no se pudo comprobar: " + q(error), true);
	for (auto &f : filas) {
		f.marca->setEnabled(false);
		f.cuenta->clear();
	}
	boton->setText("Parar");
	estado = ESPERANDO;
	vueltas_ = 0;
	reloj_.start(100);
}

void Ventana::proponer_imagen()
{
	std::string c = camara->currentData().toString().toStdString(), m = labios->currentData().toString().toStdString();
	if (c.empty() || m.empty() || !nuevos_.count(m) || !logrado)
		return;
	int base = imagen_antes_.count(c) ? imagen_antes_[c] : 0;
	espera->setValue(std::clamp(base + nuevos_[m] - antes_[m], 0, 500));
}

void Ventana::imagen()
{
	std::string c = camara->currentData().toString().toStdString();
	if (c.empty())
		return;
	OBSSourceAutoRelease f = obs_get_source_by_name(c.c_str());
	if (!f)
		return;
	OBSSourceAutoRelease filtro = obs_source_get_filter_by_name(f, FILTRO);
	int ms = espera->value();
	if (!ms) {
		if (filtro)
			obs_source_filter_remove(f, filtro);
		return;
	}
	OBSDataAutoRelease d = obs_data_create();
	obs_data_set_int(d, "delay_ms", ms);
	if (filtro) {
		obs_source_update(filtro, d);
		return;
	}
	OBSSourceAutoRelease nuevo = obs_source_create("gpu_delay", FILTRO, d, nullptr);
	if (nuevo)
		obs_source_filter_add(f, nuevo);
}
