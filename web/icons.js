const symbols = {
  play:'<path fill="currentColor" d="M5 3.9V20c0 .9.9 1.3 1.6.9l13-8c.6-.4.6-1.4 0-1.8l-13-8C5.9 2.7 5 3.1 5 3.9Z"/>',
  pause:'<path d="M8 5v14M16 5v14" stroke-width="4"/>',
  map:'<path d="m3 6 6-3 6 3 6-3v15l-6 3-6-3-6 3ZM9 3v15m6-12v15"/>',
  activity:'<path d="M2 12h4l4-9 4 18 4-9h4"/>',
  external:'<path d="m5 19 14-14M7 5h12v12"/>',
  bag:'<path d="M5 7.5h14L20 19c.1 1.4-.7 2-2 2H6c-1.3 0-2.1-.6-2-2ZM8.5 10V6a3.5 3.5 0 0 1 7 0v4"/>',
  shop:'<path d="M4 11v9h16v-9M3 8l2-5h14l2 5v1a3 3 0 0 1-6 0 3 3 0 0 1-6 0 3 3 0 0 1-6 0ZM9 9l1-6m5 6-1-6m-4 17v-5h4v5"/>',
  house:'<path d="M2 11 12 3l10 8M5 9v11h5v-6h4v6h5V9"/>',
  scooter:'<circle cx="6" cy="17" r="2.5"/><circle cx="18.5" cy="17" r="2.5"/><path stroke="#e33a24" fill="#ed3b27" stroke-width="1.2" d="M2 14Q3 9 9 10l2 4h3l1-6 3 4-4 4H2Z"/><path d="M15 14q1-3 5-2M18.5 17l-3-11h-3M4 10h5"/><rect fill="#e83a25" x="2" y="4" width="6" height="4" rx=".5" stroke="#e33a24"/>',
  pin:'<path d="M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="2.7"/>',
  route:'<circle cx="5" cy="17" r="2.7"/><circle cx="19" cy="6" r="2.7"/><path d="M8 17h9a2.8 2.8 0 0 0 0-5.6H7a2.7 2.7 0 0 1 0-5.4h9"/>',
  branch:'<path d="M5 20V9a4 4 0 0 1 4-4h10m-3-3 3 3-3 3M5 17a4 4 0 0 1 4-4h10m-3-3 3 3-3 3"/>',
  arrow:'<path d="M4 12h16m-7-7 7 7-7 7"/>',
  back:'<path d="M20 12H4m7-7-7 7 7 7"/>',
  down:'<path d="m6 9 6 6 6-6"/>',
  reset:'<path d="M3 11a9 9 0 1 1 2 7M3 4v7h7"/>',
  plus:'<path d="M5 12h14M12 5v14"/>',
  minus:'<path d="M5 12h14"/>',
  focus:'<path d="M12 2v3m0 14v3M2 12h3m14 0h3"/><circle cx="12" cy="12" r="7"/><circle fill="currentColor" cx="12" cy="12" r="1.5"/>',
  chat:'<path d="M3 21l1.1-4.5A9 9 0 1 1 8 20ZM8 10h8M8 14h5"/>',
  send:'<path d="M21 3 3 10l8 3 3 8ZM11 13 21 3"/>',
  help:'<circle cx="12" cy="12" r="9.5"/><path d="M9 9a3 3 0 1 1 5 2.3c-1.5 1.2-2 1.2-2 2.7m0 3h.01"/>',
  clock:'<circle cx="12" cy="12" r="9.5"/><path d="M12 6v6l4 2"/>',
  x:'<path d="M5 5l14 14M19 5 5 19"/>',
  payment:'<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M2 10h20m-16 5h4"/>',
  helmet:'<path d="M20 10a8 8 0 0 0-16 .5V16l5 4 7-2v-4l-6-1V9Z"/>',
  box:'<path d="M3 7l9-5 9 5v10l-9 5-9-5ZM3 7l9 5 9-5m-9 5v10M7.5 4.5l9 5"/>',
  check:'<path d="m5 12 5 5 9-10" stroke-width="2.4"/>'
};
export function icon(name) {
  return `<i data-icon="${name}" aria-hidden="true"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${symbols[name]}</svg></i>`;
}
document.querySelectorAll('i[data-icon]').forEach(node => {node.outerHTML = icon(node.dataset.icon)});
