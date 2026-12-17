import { useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { ArrowRight } from 'lucide-react';
import { Logo } from './components/Logo';
import { ACCOUNTS, setAccount } from './app/account';
import { clearWorkspace } from './storage';
import './home.css';

/** Choose between the ready-made demo bakery and a workspace of your own. */
export default function SignIn() {
  const navigate = useNavigate();
  const [opening, setOpening] = useState(false);
  const openBakery = async () => {
    setOpening(true);
    // Every sign-in starts from the same sample day, dated today.
    await clearWorkspace(ACCOUNTS.bakery.storeKey);
    setAccount('bakery');
    navigate('/app');
  };
  return <div className="gh gh-signin">
    <header className="gh-header gh-wrap"><Link className="gh-brand" to="/" aria-label="GridShift home"><Logo size={40} /></Link></header>
    <main className="gh-wrap">
      <h1>Sign in</h1>
      <div className="gh-accounts">
        <section className="gh-account gh-account-demo" aria-labelledby="gh-bakery">
          <h2 id="gh-bakery">{ACCOUNTS.bakery.name}</h2>
          <p>A demo bakery with today’s jobs filled in. Its phone agent and Live call page are connected.</p>
          <button type="button" className="gh-button gh-button-gold" disabled={opening} onClick={() => void openBakery()}>{opening ? 'Opening…' : 'Sign in to the demo'}<ArrowRight size={20} aria-hidden="true" /></button>
          <p className="gh-note">No password needed. Each sign-in starts the planner’s sample day again.</p>
        </section>
        <section className="gh-account" aria-labelledby="gh-own">
          <h2 id="gh-own">Your own business</h2>
          <p>Plan your own jobs. They are saved on this device, so you don’t need an account.</p>
          <button type="button" className="gh-button gh-button-light" onClick={() => { setAccount('guest'); navigate('/app'); }}>Open the planner</button>
        </section>
      </div>
    </main>
  </div>;
}
