"""Fichas dimensionales (mm). Cada tabla declara su norma. verified=False: valores a confrontar con la ficha
del fabricante antes de fabricar; el CAD es valido para ingenieria preliminar/dinamica."""

# ISO 4014/4017 (tornillo hex), ISO 4032 (tuerca), ISO 7089 (rondana plana)
METRIC = {
    "M6":  {"pitch": 1.0,  "s": 10, "k": 4.0,  "m": 5.2,  "w_d1": 6.4,  "w_d2": 12, "w_h": 1.6},
    "M8":  {"pitch": 1.25, "s": 13, "k": 5.3,  "m": 6.8,  "w_d1": 8.4,  "w_d2": 16, "w_h": 1.6},
    "M10": {"pitch": 1.5,  "s": 16, "k": 6.4,  "m": 8.4,  "w_d1": 10.5, "w_d2": 20, "w_h": 2.0},
    "M12": {"pitch": 1.75, "s": 18, "k": 7.5,  "m": 10.8, "w_d1": 13.0, "w_d2": 24, "w_h": 2.5},
    "M16": {"pitch": 2.0,  "s": 24, "k": 10.0, "m": 14.8, "w_d1": 17.0, "w_d2": 30, "w_h": 3.0},
}
METRIC_SOURCE = "ISO 4014 / ISO 4032 / ISO 7089 (valores nominales de tabla)"

# ASME B16.5 clase 150, cara realzada 1.6 mm, cuello soldable. NPS -> mm
B165_150 = {
    "1":  {"pipe_od": 33.4,  "bore": 26.6,  "od": 108.0, "t": 14.3, "bc": 79.4,  "n": 4, "hole": 15.9, "rf": 50.8,  "hub": 52.3,  "len": 53.8},
    "2":  {"pipe_od": 60.3,  "bore": 52.5,  "od": 152.4, "t": 19.1, "bc": 120.7, "n": 4, "hole": 19.1, "rf": 92.1,  "hub": 92.1,  "len": 63.5},
    "3":  {"pipe_od": 88.9,  "bore": 77.9,  "od": 190.5, "t": 23.9, "bc": 152.4, "n": 4, "hole": 19.1, "rf": 127.0, "hub": 127.0, "len": 71.4},
    "4":  {"pipe_od": 114.3, "bore": 102.3, "od": 228.6, "t": 23.9, "bc": 190.5, "n": 8, "hole": 19.1, "rf": 157.2, "hub": 157.2, "len": 76.2},
}
B165_SOURCE = "ASME B16.5 clase 150 WN RF, tubo sch 40 (cargadas de la norma; confrontar con ficha del fabricante)"
RF_HEIGHT = 1.6

# Valvula de compuerta bridada clase 150: cara a cara ASME B16.10; resto del fabricante tipico (SUPUESTO)
GATE_VALVE = {
    "2": {"f2f": 178.0, "body_d": 110.0, "bonnet_d": 90.0,  "bonnet_h": 70.0,  "stem_d": 16.0, "stem_h": 190.0, "yoke_w": 120.0, "wheel_d": 200.0, "wheel_rim": 12.0},
    "3": {"f2f": 203.0, "body_d": 150.0, "bonnet_d": 120.0, "bonnet_h": 90.0,  "stem_d": 20.0, "stem_h": 250.0, "yoke_w": 150.0, "wheel_d": 280.0, "wheel_rim": 14.0},
    "4": {"f2f": 229.0, "body_d": 180.0, "bonnet_d": 150.0, "bonnet_h": 110.0, "stem_d": 24.0, "stem_h": 300.0, "yoke_w": 180.0, "wheel_d": 350.0, "wheel_rim": 16.0},
}
GATE_SOURCE = "cara a cara ASME B16.10 clase 150; demas cotas SUPUESTAS (assumed=true) de valvula tipica"
