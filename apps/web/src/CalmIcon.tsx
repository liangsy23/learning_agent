export function CalmIcon({name}:{name:string}) {
 const paths:Record<string,React.ReactNode>={
 sound:<path d="M3 11v2M7 6v12M12 3v18M17 7v10M21 10v4"/>,
 bell:<path d="M10 20a2.3 2.3 0 0 0 4 0M12 3a6 6 0 0 0-6 6c0 3-.5 5-2 7h16c-1.5-2-2-4-2-7a6 6 0 0 0-6-6z"/>,
 play:<path fill="currentColor" stroke="none" d="M6 4a1 1 0 0 1 1.5-.85l13 8a1 1 0 0 1 0 1.7l-13 8A1 1 0 0 1 6 20Z"/>,
 note:<><path d="M5 4h14v12l-5 5H5zM14 21v-5h5M8 8h8M8 12h5"/></>,
 thumbtack:<path d="M16 3l5 5-4 1-4 5v3l-6-6h3l5-4zM10 14l-7 7"/>,
 forward:<path d="m9 5 7 7-7 7"/>,
 explore:<><circle cx="12" cy="12" r="9"/><path d="m16 8-2.7 5.3L8 16l2.7-5.3Z"/></>,
 learn:<><path d="m2 9 10-5 10 5-10 5zM6 11v6c4 3 8 3 12 0v-6m4-2v7"/></>,
 tick:<path d="m5 12 4 4L19 6"/>,
 history:<><path d="M3 5v5h5M3.5 10a9 9 0 1 1 1 7M12 7v5l3 2"/></>,
 box:<><path d="M3 8V5a2 2 0 0 1 2-2h3m8 0h3a2 2 0 0 1 2 2v3M3 16v3a2 2 0 0 0 2 2h3m8 0h3a2 2 0 0 0 2-2v-3"/></>,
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
