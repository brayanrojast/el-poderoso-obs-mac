#pragma once
#include "escucha.hpp"

#include <QCheckBox>
#include <QComboBox>
#include <QDialog>
#include <QLabel>
#include <QProgressBar>
#include <QPushButton>
#include <QSpinBox>
#include <QTimer>
#include <QVBoxLayout>

#include <map>

class Ventana : public QDialog {
public:
	explicit Ventana(QWidget *padre);
	void refrescar(); // vuelve a leer las fuentes de OBS
	void soltar();    // suelta todo lo de OBS (cierre o cambio de colección)

	enum Estado { QUIETO, OYENDO, ESPERANDO, COMPROBANDO };
	Estado estado = QUIETO;
	bool logrado = false;    // el último intento terminó bien
	bool comprobado = false; // y una segunda escucha lo confirmó

	struct Fila {
		std::string nombre;
		QCheckBox *marca;
		QProgressBar *nivel;
		QLabel *cuenta, *ajuste;
	};
	std::vector<Fila> filas;
	QPushButton *boton, *deshacer, *aplicar;
	QLabel *mensaje;
	QComboBox *camara, *labios;
	QSpinBox *espera;

protected:
	void hideEvent(QHideEvent *e) override;
	void showEvent(QShowEvent *e) override;

private:
	void pulsar();
	void latido();
	void evaluar(bool a_tiempo);
	void poner();
	void terminar(const QString &texto, bool bien);
	void decir(const QString &texto, const char *color = nullptr);
	void ajustes();
	void imagen();         // aplica la espera a la cámara elegida
	void proponer_imagen(); // la calcula según el micrófono que iba con los labios
	bool al_aire() const;

	Escucha escucha_;
	QTimer reloj_;
	QVBoxLayout *lista_;
	int vueltas_ = 0, afinadas_ = 0;
	std::map<std::string, int> antes_, nuevos_; // desfase por fuente, en ms
	std::map<std::string, int> imagen_antes_;   // espera de cada cámara antes del cambio
	bool llenando_ = false;
};
