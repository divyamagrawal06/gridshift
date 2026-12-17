import { useEffect } from 'react';
import diagram from './assets/architecture.svg?url';
import styles from './Architecture.module.css';

const ALT = 'How GridShift runs on AWS. The web app, phone agent and chat apps reach one Lambda through API Gateway. It uses DynamoDB and S3. '
  + 'Chat messages pass through an SQS inbox, a worker Lambda, an SQS outbox and a delivery Lambda. EventBridge starts the hourly power-cut notice refresh and the optional evening call.';

/** The AWS diagram on its own, sized to fill the window. Small screens scroll sideways so the labels stay readable. */
export default function Architecture() {
  useEffect(() => {
    const before = document.title;
    document.title = 'GridShift: how it runs on AWS';
    return () => { document.title = before; };
  }, []);
  return <main className={styles.page} tabIndex={0} aria-label="AWS architecture diagram">
    <img className={styles.diagram} src={diagram} alt={ALT} width={1920} height={1080} />
  </main>;
}
