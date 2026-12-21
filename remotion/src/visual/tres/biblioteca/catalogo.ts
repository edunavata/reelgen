// Generado por scripts/assets/biblioteca.py. No editar a mano.

import m_sofa from "./sofa.glb";
import m_sofa_pequeno from "./sofa_pequeno.glb";
import m_silla from "./silla.glb";
import m_taburete from "./taburete.glb";
import m_mesa from "./mesa.glb";
import m_mesa_grande from "./mesa_grande.glb";
import m_cama from "./cama.glb";
import m_cama_doble from "./cama_doble.glb";
import m_mesilla from "./mesilla.glb";
import m_estanteria from "./estanteria.glb";
import m_balda from "./balda.glb";
import m_comoda from "./comoda.glb";
import m_planta from "./planta.glb";
import m_planta_alta from "./planta_alta.glb";
import m_nevera from "./nevera.glb";
import m_horno from "./horno.glb";
import m_fregadero from "./fregadero.glb";
import m_plato from "./plato.glb";
import m_lampara_pie from "./lampara_pie.glb";
import m_flexo from "./flexo.glb";
import m_lampara_techo from "./lampara_techo.glb";
import m_vater from "./vater.glb";
import m_lavadora from "./lavadora.glb";
import m_banera from "./banera.glb";
import m_papelera from "./papelera.glb";
import m_puerta from "./puerta.glb";
import m_ventana from "./ventana.glb";
import m_alfombra from "./alfombra.glb";
import m_cortinas from "./cortinas.glb";
import m_casa_baja from "./casa_baja.glb";
import m_edificio_2 from "./edificio_2.glb";
import m_edificio_balcon from "./edificio_balcon.glb";
import m_edificio_4 from "./edificio_4.glb";
import m_edificio_alto from "./edificio_alto.glb";
import m_semaforo from "./semaforo.glb";
import m_farola from "./farola.glb";
import m_senal_stop from "./senal_stop.glb";
import m_senal_prohibido from "./senal_prohibido.glb";
import m_ordenador from "./ordenador.glb";
import m_pantalla from "./pantalla.glb";
import m_antena from "./antena.glb";
import m_cartel_neon from "./cartel_neon.glb";
import m_arbol from "./arbol.glb";
import m_arbol_otono from "./arbol_otono.glb";
import m_arbol_seco from "./arbol_seco.glb";
import m_pino from "./pino.glb";
import m_palmera from "./palmera.glb";
import m_arbusto from "./arbusto.glb";
import m_cactus from "./cactus.glb";
import m_roca from "./roca.glb";
import m_tronco from "./tronco.glb";
import m_flores from "./flores.glb";
import m_manzana from "./manzana.glb";
import m_naranja from "./naranja.glb";
import m_calabaza from "./calabaza.glb";
import m_seta from "./seta.glb";
import m_maiz from "./maiz.glb";
import m_lechuga from "./lechuga.glb";
import m_movil from "./movil.glb";
import m_mochila from "./mochila.glb";
import m_bateria from "./bateria.glb";
import m_hoguera from "./hoguera.glb";
import m_botiquin from "./botiquin.glb";
import m_radio from "./radio.glb";
import m_tienda_campana from "./tienda_campana.glb";
import m_botella from "./botella.glb";
import m_lata from "./lata.glb";
import m_cerilla from "./cerilla.glb";
import m_bidon from "./bidon.glb";
import m_brujula from "./brujula.glb";
import m_sarten from "./sarten.glb";
import m_cofre_oro from "./cofre_oro.glb";
import m_lingotes from "./lingotes.glb";
import m_corona from "./corona.glb";
import m_corazon from "./corazon.glb";
import m_corazon_roto from "./corazon_roto.glb";
import m_llave from "./llave.glb";
import m_candado from "./candado.glb";
import m_libro from "./libro.glb";
import m_pocion from "./pocion.glb";
import m_cristal from "./cristal.glb";
import m_pergamino from "./pergamino.glb";
import m_moneda from "./moneda.glb";
import m_estrella from "./estrella.glb";
import m_rayo from "./rayo.glb";
import m_gema from "./gema.glb";
import m_bandera_meta from "./bandera_meta.glb";
import m_bloque_pregunta from "./bloque_pregunta.glb";
import m_bloque_exclamacion from "./bloque_exclamacion.glb";
import m_bomba from "./bomba.glb";
import m_calavera from "./calavera.glb";
import m_nube from "./nube.glb";
import m_cofre from "./cofre.glb";
import m_escaleras from "./escaleras.glb";
import m_numero_0 from "./numero_0.glb";
import m_numero_1 from "./numero_1.glb";
import m_numero_2 from "./numero_2.glb";
import m_numero_3 from "./numero_3.glb";
import m_numero_4 from "./numero_4.glb";
import m_numero_5 from "./numero_5.glb";
import m_numero_6 from "./numero_6.glb";
import m_numero_7 from "./numero_7.glb";
import m_numero_8 from "./numero_8.glb";
import m_numero_9 from "./numero_9.glb";
import m_perro from "./perro.glb";
import m_husky from "./husky.glb";
import m_lobo from "./lobo.glb";
import m_zorro from "./zorro.glb";
import m_vaca from "./vaca.glb";
import m_toro from "./toro.glb";
import m_caballo from "./caballo.glb";
import m_burro from "./burro.glb";
import m_ciervo from "./ciervo.glb";
import m_alpaca from "./alpaca.glb";
import m_maniqui from "./maniqui.glb";

export type EntradaBiblioteca = {
  url: string;
  grupo: string;
  animaciones: readonly string[];
  metros: number; // alto real aproximado
};

export const BIBLIOTECA: Record<string, EntradaBiblioteca> = {
  sofa: { url: m_sofa, grupo: "casa", animaciones: [], metros: 0.85 },
  sofa_pequeno: { url: m_sofa_pequeno, grupo: "casa", animaciones: [], metros: 0.85 },
  silla: { url: m_silla, grupo: "casa", animaciones: [], metros: 0.95 },
  taburete: { url: m_taburete, grupo: "casa", animaciones: [], metros: 0.65 },
  mesa: { url: m_mesa, grupo: "casa", animaciones: [], metros: 0.75 },
  mesa_grande: { url: m_mesa_grande, grupo: "casa", animaciones: [], metros: 0.75 },
  cama: { url: m_cama, grupo: "casa", animaciones: [], metros: 0.6 },
  cama_doble: { url: m_cama_doble, grupo: "casa", animaciones: [], metros: 0.6 },
  mesilla: { url: m_mesilla, grupo: "casa", animaciones: [], metros: 0.55 },
  estanteria: { url: m_estanteria, grupo: "casa", animaciones: [], metros: 1.9 },
  balda: { url: m_balda, grupo: "casa", animaciones: [], metros: 0.3 },
  comoda: { url: m_comoda, grupo: "casa", animaciones: [], metros: 0.9 },
  planta: { url: m_planta, grupo: "casa", animaciones: [], metros: 0.6 },
  planta_alta: { url: m_planta_alta, grupo: "casa", animaciones: [], metros: 1.4 },
  nevera: { url: m_nevera, grupo: "casa", animaciones: [], metros: 1.8 },
  horno: { url: m_horno, grupo: "casa", animaciones: [], metros: 0.9 },
  fregadero: { url: m_fregadero, grupo: "casa", animaciones: [], metros: 0.9 },
  plato: { url: m_plato, grupo: "casa", animaciones: [], metros: 0.03 },
  lampara_pie: { url: m_lampara_pie, grupo: "casa", animaciones: [], metros: 1.7 },
  flexo: { url: m_flexo, grupo: "casa", animaciones: [], metros: 0.45 },
  lampara_techo: { url: m_lampara_techo, grupo: "casa", animaciones: [], metros: 0.5 },
  vater: { url: m_vater, grupo: "casa", animaciones: [], metros: 0.8 },
  lavadora: { url: m_lavadora, grupo: "casa", animaciones: [], metros: 0.85 },
  banera: { url: m_banera, grupo: "casa", animaciones: [], metros: 0.6 },
  papelera: { url: m_papelera, grupo: "casa", animaciones: [], metros: 0.4 },
  puerta: { url: m_puerta, grupo: "casa", animaciones: [], metros: 2.1 },
  ventana: { url: m_ventana, grupo: "casa", animaciones: [], metros: 1.5 },
  alfombra: { url: m_alfombra, grupo: "casa", animaciones: [], metros: 0.02 },
  cortinas: { url: m_cortinas, grupo: "casa", animaciones: [], metros: 2.3 },
  casa_baja: { url: m_casa_baja, grupo: "ciudad", animaciones: [], metros: 4 },
  edificio_2: { url: m_edificio_2, grupo: "ciudad", animaciones: [], metros: 7 },
  edificio_balcon: { url: m_edificio_balcon, grupo: "ciudad", animaciones: [], metros: 10 },
  edificio_4: { url: m_edificio_4, grupo: "ciudad", animaciones: [], metros: 13 },
  edificio_alto: { url: m_edificio_alto, grupo: "ciudad", animaciones: [], metros: 20 },
  semaforo: { url: m_semaforo, grupo: "ciudad", animaciones: [], metros: 3.5 },
  farola: { url: m_farola, grupo: "ciudad", animaciones: [], metros: 5 },
  senal_stop: { url: m_senal_stop, grupo: "ciudad", animaciones: [], metros: 2.5 },
  senal_prohibido: { url: m_senal_prohibido, grupo: "ciudad", animaciones: [], metros: 2.5 },
  ordenador: { url: m_ordenador, grupo: "ciudad", animaciones: [], metros: 0.5 },
  pantalla: { url: m_pantalla, grupo: "ciudad", animaciones: [], metros: 0.7 },
  antena: { url: m_antena, grupo: "ciudad", animaciones: [], metros: 3 },
  cartel_neon: { url: m_cartel_neon, grupo: "ciudad", animaciones: [], metros: 1.5 },
  arbol: { url: m_arbol, grupo: "naturaleza", animaciones: [], metros: 6 },
  arbol_otono: { url: m_arbol_otono, grupo: "naturaleza", animaciones: [], metros: 6 },
  arbol_seco: { url: m_arbol_seco, grupo: "naturaleza", animaciones: [], metros: 5 },
  pino: { url: m_pino, grupo: "naturaleza", animaciones: [], metros: 8 },
  palmera: { url: m_palmera, grupo: "naturaleza", animaciones: [], metros: 7 },
  arbusto: { url: m_arbusto, grupo: "naturaleza", animaciones: [], metros: 1 },
  cactus: { url: m_cactus, grupo: "naturaleza", animaciones: [], metros: 2 },
  roca: { url: m_roca, grupo: "naturaleza", animaciones: [], metros: 1 },
  tronco: { url: m_tronco, grupo: "naturaleza", animaciones: [], metros: 0.4 },
  flores: { url: m_flores, grupo: "naturaleza", animaciones: [], metros: 0.4 },
  manzana: { url: m_manzana, grupo: "naturaleza", animaciones: [], metros: 0.08 },
  naranja: { url: m_naranja, grupo: "naturaleza", animaciones: [], metros: 0.08 },
  calabaza: { url: m_calabaza, grupo: "naturaleza", animaciones: [], metros: 0.35 },
  seta: { url: m_seta, grupo: "naturaleza", animaciones: [], metros: 0.12 },
  maiz: { url: m_maiz, grupo: "naturaleza", animaciones: [], metros: 0.25 },
  lechuga: { url: m_lechuga, grupo: "naturaleza", animaciones: [], metros: 0.2 },
  movil: { url: m_movil, grupo: "objetos", animaciones: [], metros: 0.15 },
  mochila: { url: m_mochila, grupo: "objetos", animaciones: [], metros: 0.5 },
  bateria: { url: m_bateria, grupo: "objetos", animaciones: [], metros: 0.06 },
  hoguera: { url: m_hoguera, grupo: "objetos", animaciones: [], metros: 0.8 },
  botiquin: { url: m_botiquin, grupo: "objetos", animaciones: [], metros: 0.15 },
  radio: { url: m_radio, grupo: "objetos", animaciones: [], metros: 0.25 },
  tienda_campana: { url: m_tienda_campana, grupo: "objetos", animaciones: [], metros: 1.5 },
  botella: { url: m_botella, grupo: "objetos", animaciones: [], metros: 0.25 },
  lata: { url: m_lata, grupo: "objetos", animaciones: [], metros: 0.12 },
  cerilla: { url: m_cerilla, grupo: "objetos", animaciones: [], metros: 0.05 },
  bidon: { url: m_bidon, grupo: "objetos", animaciones: [], metros: 0.45 },
  brujula: { url: m_brujula, grupo: "objetos", animaciones: [], metros: 0.05 },
  sarten: { url: m_sarten, grupo: "objetos", animaciones: [], metros: 0.08 },
  cofre_oro: { url: m_cofre_oro, grupo: "objetos", animaciones: [], metros: 0.6 },
  lingotes: { url: m_lingotes, grupo: "objetos", animaciones: [], metros: 0.15 },
  corona: { url: m_corona, grupo: "objetos", animaciones: [], metros: 0.2 },
  corazon: { url: m_corazon, grupo: "objetos", animaciones: [], metros: 0.3 },
  corazon_roto: { url: m_corazon_roto, grupo: "objetos", animaciones: [], metros: 0.3 },
  llave: { url: m_llave, grupo: "objetos", animaciones: [], metros: 0.08 },
  candado: { url: m_candado, grupo: "objetos", animaciones: [], metros: 0.1 },
  libro: { url: m_libro, grupo: "objetos", animaciones: [], metros: 0.05 },
  pocion: { url: m_pocion, grupo: "objetos", animaciones: [], metros: 0.2 },
  cristal: { url: m_cristal, grupo: "objetos", animaciones: [], metros: 0.4 },
  pergamino: { url: m_pergamino, grupo: "objetos", animaciones: [], metros: 0.3 },
  moneda: { url: m_moneda, grupo: "objetos", animaciones: [], metros: 0.03 },
  estrella: { url: m_estrella, grupo: "objetos", animaciones: [], metros: 0.4 },
  rayo: { url: m_rayo, grupo: "objetos", animaciones: [], metros: 0.5 },
  gema: { url: m_gema, grupo: "objetos", animaciones: [], metros: 0.1 },
  bandera_meta: { url: m_bandera_meta, grupo: "objetos", animaciones: [], metros: 2 },
  bloque_pregunta: { url: m_bloque_pregunta, grupo: "objetos", animaciones: [], metros: 1 },
  bloque_exclamacion: { url: m_bloque_exclamacion, grupo: "objetos", animaciones: [], metros: 1 },
  bomba: { url: m_bomba, grupo: "objetos", animaciones: [], metros: 0.4 },
  calavera: { url: m_calavera, grupo: "objetos", animaciones: ["Bite_Front", "Bite_InPlace", "Dance", "Death", "HitRecieve", "Idle", "Jump", "No", "Walk", "Yes"], metros: 0.25 },
  nube: { url: m_nube, grupo: "objetos", animaciones: [], metros: 1.5 },
  cofre: { url: m_cofre, grupo: "objetos", animaciones: ["Chest_Close", "Chest_Open"], metros: 0.6 },
  escaleras: { url: m_escaleras, grupo: "objetos", animaciones: [], metros: 1 },
  numero_0: { url: m_numero_0, grupo: "objetos", animaciones: [], metros: 1 },
  numero_1: { url: m_numero_1, grupo: "objetos", animaciones: [], metros: 1 },
  numero_2: { url: m_numero_2, grupo: "objetos", animaciones: [], metros: 1 },
  numero_3: { url: m_numero_3, grupo: "objetos", animaciones: [], metros: 1 },
  numero_4: { url: m_numero_4, grupo: "objetos", animaciones: [], metros: 1 },
  numero_5: { url: m_numero_5, grupo: "objetos", animaciones: [], metros: 1 },
  numero_6: { url: m_numero_6, grupo: "objetos", animaciones: [], metros: 1 },
  numero_7: { url: m_numero_7, grupo: "objetos", animaciones: [], metros: 1 },
  numero_8: { url: m_numero_8, grupo: "objetos", animaciones: [], metros: 1 },
  numero_9: { url: m_numero_9, grupo: "objetos", animaciones: [], metros: 1 },
  perro: { url: m_perro, grupo: "animales", animaciones: ["Attack", "Death", "Eating", "Gallop", "Gallop_Jump", "Idle", "Idle_2", "Idle_2_HeadLow", "Idle_HitReact_Left", "Idle_HitReact_Right", "Jump_ToIdle", "Walk"], metros: 0.45 },
  husky: { url: m_husky, grupo: "animales", animaciones: ["Attack", "Death", "Eating", "Gallop", "Gallop_Jump", "Idle", "Idle_2", "Idle_2_HeadLow", "Idle_HitReact_Left", "Idle_HitReact_Right", "Jump_ToIdle", "Walk"], metros: 0.6 },
  lobo: { url: m_lobo, grupo: "animales", animaciones: ["Attack", "Death", "Eating", "Gallop", "Gallop_Jump", "Idle", "Idle_2", "Idle_2_HeadLow", "Idle_HitReact_Left", "Idle_HitReact_Right", "Jump_ToIdle", "Walk"], metros: 0.8 },
  zorro: { url: m_zorro, grupo: "animales", animaciones: ["Attack", "Death", "Eating", "Gallop", "Gallop_Jump", "Idle", "Idle_2", "Idle_2_HeadLow", "Idle_HitReact_Left", "Idle_HitReact_Right", "Jump_ToIdle", "Walk"], metros: 0.4 },
  vaca: { url: m_vaca, grupo: "animales", animaciones: ["Attack_Headbutt", "Attack_Kick", "Death", "Eating", "Gallop", "Gallop_Jump", "Idle", "Idle_2", "Idle_Headlow", "Idle_HitReact_Left", "Jump_toIdle", "Walk"], metros: 1.5 },
  toro: { url: m_toro, grupo: "animales", animaciones: ["Attack_Headbutt", "Attack_Kick", "Death", "Eating", "Gallop", "Gallop_Jump", "Idle", "Idle_2", "Idle_Headlow", "Idle_HitReact_Left", "Jump_toIdle", "Walk"], metros: 1.6 },
  caballo: { url: m_caballo, grupo: "animales", animaciones: ["Attack_Headbutt", "Attack_Kick", "Death", "Eating", "Gallop", "Gallop_Jump", "Idle", "Idle_2", "Idle_Headlow", "Idle_HitReact_Left", "Idle_HitReact_Right", "Jump_toIdle", "Walk"], metros: 1.7 },
  burro: { url: m_burro, grupo: "animales", animaciones: ["Attack_Headbutt", "Attack_Kick", "Death", "Eating", "Gallop", "Gallop_Jump", "Idle", "Idle_2", "Idle_Headlow", "Idle_HitReact_Left", "Idle_HitReact_Right", "Jump_toIdle", "Walk"], metros: 1.3 },
  ciervo: { url: m_ciervo, grupo: "animales", animaciones: ["Attack_Headbutt", "Attack_Kick", "Death", "Eating", "Gallop", "Gallop_Jump", "Idle", "Idle_2", "Idle_Headlow", "Idle_HitReact_Left", "Idle_HitReact_Right", "Jump_toIdle", "Walk"], metros: 1.4 },
  alpaca: { url: m_alpaca, grupo: "animales", animaciones: ["Attack_Headbutt", "Attack_Kick", "Death", "Eating", "Gallop", "Gallop_Jump", "Idle", "Idle_2", "Idle_Headlow", "Idle_HitReact_Left", "Idle_HitReact_Right", "Jump_toIdle", "Walk"], metros: 1.6 },
  maniqui: { url: m_maniqui, grupo: "personas", animaciones: ["A_TPose", "Crouch_Fwd_Loop", "Crouch_Idle_Loop", "Dance_Loop", "Death01", "Driving_Loop", "Fixing_Kneeling", "Hit_Chest", "Hit_Head", "Idle_Loop", "Idle_Talking_Loop", "Idle_Torch_Loop", "Interact", "Jog_Fwd_Loop", "Jump_Land", "Jump_Loop", "Jump_Start", "PickUp_Table", "Pistol_Aim_Down", "Pistol_Aim_Neutral", "Pistol_Aim_Up", "Pistol_Idle_Loop", "Pistol_Reload", "Pistol_Shoot", "Punch_Cross", "Punch_Enter", "Punch_Jab", "Push_Loop", "Roll", "Roll_RM", "Sitting_Enter", "Sitting_Exit", "Sitting_Idle_Loop", "Sitting_Talking_Loop", "Spell_Simple_Enter", "Spell_Simple_Exit", "Spell_Simple_Idle_Loop", "Spell_Simple_Shoot", "Sprint_Loop", "Swim_Fwd_Loop", "Swim_Idle_Loop", "Sword_Attack", "Sword_Attack_RM", "Sword_Idle", "Walk_Formal_Loop", "Walk_Loop"], metros: 1.8 },
};
