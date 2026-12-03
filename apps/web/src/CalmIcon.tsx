export function CalmIcon({name}:{name:string}) {
 const paths:Record<string,React.ReactNode>={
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
