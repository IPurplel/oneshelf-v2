import { uuid } from './uuid';

const KEY = 'oneshelf.client_id';

export function getClientId(): string {
  let id = localStorage.getItem(KEY);
  if (!id) {
    id = uuid();
    localStorage.setItem(KEY, id);
  }
  return id;
}

/** Untranslated ("Phone"/"Tablet"/"Desktop"); translate at display time. Sent as client_label (<= 40 chars). */
export function getClientLabel(): 'Phone' | 'Tablet' | 'Desktop' {
  const ua = navigator.userAgent;
  if (/iPad|Tablet|Android(?!.*Mobile)/i.test(ua)) return 'Tablet';
  if (/Mobi|iPhone|Android/i.test(ua)) return 'Phone';
  return 'Desktop';
}
