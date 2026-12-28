import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { ChapterFrame } from './ChapterFrame';

const drawn = () => new Promise((resolve) => setTimeout(resolve, 60));

function setup() {
  const onDocument = vi.fn();
  const onLoad = vi.fn();
  render(
    <ChapterFrame
      url="/x"
      title="Book text"
      shown
      laidOut
      frameRef={() => {}}
      onDocument={onDocument}
      onLoad={onLoad}
    />,
  );
  const frame = screen.getByTitle('Book text') as HTMLIFrameElement;
  const arrive = () => {
    const doc = frame.contentDocument as Document;
    doc.open();
    doc.write('<!doctype html><html><head></head><body><p>text');
  };
  return { frame, arrive, onDocument, onLoad };
}

describe('ChapterFrame', () => {
  it('hands over the document as soon as it is there, before its load, and once', async () => {
    const { frame, arrive, onDocument, onLoad } = setup();
    // jsdom loads the frame at once: hold its `load` back, as a long chapter does
    frame.addEventListener('load', (event) => event.stopImmediatePropagation(), true);
    await drawn();
    expect(onDocument).not.toHaveBeenCalled(); // nothing has arrived yet
    arrive();
    await drawn();
    expect(onDocument).toHaveBeenCalledExactlyOnceWith(frame.contentDocument);
    expect(onLoad).not.toHaveBeenCalled();
  });

  it('stops looking once the frame has loaded', async () => {
    const { frame, arrive, onDocument, onLoad } = setup();
    fireEvent.load(frame);
    expect(onLoad).toHaveBeenCalled();
    arrive();
    await drawn();
    expect(onDocument).not.toHaveBeenCalled();
  });
});
