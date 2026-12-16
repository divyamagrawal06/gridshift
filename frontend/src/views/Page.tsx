import type { ReactNode } from 'react';
import styles from './Page.module.css';

export function PageHeader({ title, children, actions }: { title: string; children?: ReactNode; actions?: ReactNode }) {
  return <header className={styles.header}>
    <div className={styles.headerText}><h1>{title}</h1>{children && <p>{children}</p>}</div>
    {actions && <div className={styles.actions}>{actions}</div>}
  </header>;
}

export function Section({ title, aside, children, id, flush = false }: { title: string; aside?: ReactNode; children: ReactNode; id?: string; flush?: boolean }) {
  return <section className={styles.section} data-flush={flush} aria-labelledby={id}>
    <div className={styles.sectionHead}><h2 id={id}>{title}</h2>{aside}</div>
    {children}
  </section>;
}

export { styles as pageStyles };
