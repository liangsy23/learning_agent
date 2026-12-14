export function CalmIcon({name}:{name:string}) {
 const paths:Record<string,React.ReactNode>={
 user:<><circle cx="12" cy="8" r="4"/><path d="M4 21v-2a8 5 0 0 1 16 0v2"/></>,
 camera:<><path d="M3 7h5l2-3h4l2 3h5v13H3Z"/><circle cx="12" cy="13" r="4"/></>,
 copy:<><rect x="8" y="8" width="13" height="13" rx="2"/><path d="M15 5V3H4a1 1 0 0 0-1 1v11h2"/></>,
 edit:<path d="M12 4H5Q3 4 3 6v13q0 2 2 2h13q2 0 2-2v-7M9 15l1-4 9-9 3 3-9 9Z"/>,
 quote:<path fill="currentColor" stroke="none" d="M10 4C5 6 2 10 2 15q0 5 4.5 5a4 4 0 1 0 0-8Q7 9 11 6ZM21 4c-5 2-8 6-8 11q0 5 4.5 5a4 4 0 1 0 0-8q.5-3 4.5-6Z"/>,
 panel:<><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M10 4v16"/></>,
 pin:<><path d="M12 22S4 14 4 10a8 8 0 0 1 16 0c0 4-8 12-8 12Z"/><circle cx="12" cy="10" r="2.5"/></>,
 grid:<path d="M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z"/>,
 list:<path d="M4 5h16M4 12h16M4 19h16"/>,
 layers:<path d="m2 8 10-5 10 5-10 5ZM2 12l10 5 10-5M2 16l10 5 10-5"/>,
 chat:<><path d="M20 15a4 4 0 0 1-4 4H8l-5 3V7a4 4 0 0 1 4-4h9a4 4 0 0 1 4 4z"/></>,
 book:<><path d="M4 3h11a4 4 0 0 1 4 4v15H8a4 4 0 0 1-4-4z"/><path d="M4 18a3 3 0 0 1 3-3h12M8 7h7"/></>,
 check:<><rect x="3" y="3" width="18" height="18" rx="5"/><path d="m8 12 3 3 5-6"/></>,
 search:<><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/></>,
 more:<>{[5,12,19].map(cx=><circle key={cx} cx={cx} cy="12" r="1"/>)}</>,
 down:<path d="M12 5v14m-6-6 6 6 6-6"/>,
 plus:<path d="M12 4v16M4 12h16"/>,up:<path d="M12 19V5m-6 6 6-6 6 6"/>,back:<path d="m14 5-7 7 7 7"/>,
 mic:<><rect x="8" y="2" width="8" height="13" rx="4"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3m-4 0h8"/></>,
 calendar:<><rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v5m10-5v5M3 11h18"/></>,stop:<rect x="6" y="6" width="12" height="12" rx="2"/>
 ,folder:<><path d="M3 7V5a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></>
 ,sparkles:<><path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5zM20 2v4m-2-2h4"/></>
 ,settings:<><path d="M4 6h16M4 12h16M4 18h16"/><circle cx="9" cy="6" r="2"/><circle cx="16" cy="12" r="2"/><circle cx="7" cy="18" r="2"/></>
 ,close:<path d="m6 6 12 12M18 6 6 18"/>,file:<><path d="M5 3h9l5 5v13H5zM14 3v5h5M8 12h8M8 16h6"/></>
 };
 return <svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">{paths[name]||paths.book}</svg>
}
