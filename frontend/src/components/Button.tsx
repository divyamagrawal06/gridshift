import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { LoaderCircle } from 'lucide-react';
import styles from './Button.module.css';

type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'secondary' | 'ghost';
  size?: 'md' | 'sm';
  icon?: ReactNode;
  loading?: boolean;
};

export function Button({ variant = 'secondary', size = 'md', icon, loading = false, children, className, disabled, ...rest }: Props) {
  return <button {...rest} disabled={disabled || loading} aria-busy={loading || undefined}
    className={[styles.button, styles[variant], styles[size], className].filter(Boolean).join(' ')}>
    {loading ? <LoaderCircle size={16} aria-hidden className={styles.spin} /> : icon}
    {children}
  </button>;
}

export const buttonClass = (variant: 'primary' | 'secondary' | 'ghost' = 'secondary', size: 'md' | 'sm' = 'md') =>
  [styles.button, styles[variant], styles[size]].join(' ');
