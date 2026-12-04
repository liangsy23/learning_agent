import './brand.css';

export function Brand({className=''}:{className?:string}) {
  return <span className={'alan-brand '+className}><img src="/brand/alan-avatar.png" alt="" width="32" height="32"/><span>阿蓝</span></span>;
}
