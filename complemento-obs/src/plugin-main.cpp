// Sincronizar micrófonos: complemento de OBS que iguala micrófonos con unas palmadas. Licencia GPL v2 o posterior.
#include "prueba.hpp"
#include "ventana.hpp"

#include <obs-frontend-api.h>
#include <obs-module.h>
#include <plugin-support.h>

#include <QAction>
#include <QPointer>
#include <QWidget>

OBS_DECLARE_MODULE()

static QPointer<Ventana> ventana;

static Ventana *abrir()
{
	if (!ventana)
		ventana = new Ventana(static_cast<QWidget *>(obs_frontend_get_main_window()));
	return ventana;
}

static void evento(enum obs_frontend_event e, void *)
{
	if (e == OBS_FRONTEND_EVENT_FINISHED_LOADING && qEnvironmentVariableIsSet("SINCRO_PRUEBA"))
		prueba_empezar(abrir());
	if (!ventana)
		return;
	if (e == OBS_FRONTEND_EVENT_SCENE_COLLECTION_CLEANUP)
		ventana->soltar();
	if (e == OBS_FRONTEND_EVENT_EXIT) {
		ventana->soltar();
		delete ventana;
	}
}

const char *obs_module_name(void)
{
	return "Sincronizar micrófonos";
}

const char *obs_module_description(void)
{
	return "Iguala el atraso entre micrófonos con unas palmadas";
}

bool obs_module_load(void)
{
	if (qEnvironmentVariableIsSet("SINCRO_PRUEBA"))
		prueba_registrar();
	auto *a = static_cast<QAction *>(obs_frontend_add_tools_menu_qaction("Sincronizar micrófonos"));
	QObject::connect(a, &QAction::triggered, [] {
		Ventana *v = abrir();
		v->show();
		v->raise();
		v->activateWindow();
	});
	obs_frontend_add_event_callback(evento, nullptr);
	obs_log(LOG_INFO, "cargado (versión %s)", PLUGIN_VERSION);
	return true;
}

void obs_module_unload(void)
{
	obs_frontend_remove_event_callback(evento, nullptr);
}
