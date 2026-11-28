// Retos de fotos por defecto para las tarjetas imprimibles (y, más adelante, para el álbum). Genéricos: sirven para cualquier evento.
// Un solo módulo para reutilizarlo: `retosFor(custom)` devuelve `count` retos, primero los propios del evento y luego los de esta lista.
export const RETOS_DEFAULT = [
  'Selfie con quien organizó la fiesta',
  'Foto con alguien que no conocías hace una hora',
  'La mejor pose de baile',
  'Brindis con tres personas',
  'Un abrazo grupal con al menos cinco personas',
  'Foto con la persona más elegante de la noche',
  'El gesto más gracioso que puedas hacer',
  'Una foto de los pies de toda tu mesa',
];

export function retosFor(custom, count = RETOS_DEFAULT.length, byKind = []) {
  const own = (Array.isArray(custom) ? custom : []).map(x => String(x?.text ?? x ?? '').trim()).filter(Boolean);
  const typed = (Array.isArray(byKind) ? byKind : []).filter(r => !own.includes(r));      // the ones of this event type come right after the owner's
  return [...own, ...typed, ...RETOS_DEFAULT.filter(r => !own.includes(r) && !typed.includes(r))].slice(0, count);
}
