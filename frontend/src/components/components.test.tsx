import { act, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Search } from 'lucide-react';
import { ApiError } from '../api/client';
import type { ProfileColor } from '../api/types';
import { owner, renderWithProviders } from '../test';
import { axeViolations } from '../test/axe';
import { Avatar } from './Avatar';
import { Button } from './Button';
import { Cover } from './Cover';
import { EmptyState } from './EmptyState';
import { ErrorState } from './ErrorState';
import { IconButton } from './IconButton';
import { ProgressLine } from './ProgressLine';
import { Segmented } from './Segmented';
import { Skeleton } from './Skeleton';
import { Spinner } from './Spinner';

const languages = ['ar', 'en'] as const;

describe.each(languages)('Button (%s)', (language) => {
  it('is a labelled button that passes axe, in every variant and size', async () => {
    const { container } = renderWithProviders(
      <div>
        {(['primary', 'secondary', 'quiet', 'danger'] as const).flatMap((variant) =>
          (['md', 'sm'] as const).map((size) => (
            <Button key={`${variant}${size}`} variant={variant} size={size}>
              {`${variant} ${size}`}
            </Button>
          )),
        )}
      </div>,
      { language },
    );
    expect(screen.getAllByRole('button')).toHaveLength(8);
    expect(await axeViolations(container)).toEqual([]);
  });

  it('shows a visible focus target on keyboard focus', async () => {
    renderWithProviders(<Button>حفظ</Button>, { language });
    await userEvent.tab();
    expect(screen.getByRole('button')).toHaveFocus();
  });

  it('does not fire while disabled', async () => {
    const onClick = vi.fn();
    renderWithProviders(
      <Button disabled onClick={onClick}>
        x
      </Button>,
      { language },
    );
    await userEvent.click(screen.getByRole('button'));
    expect(onClick).not.toHaveBeenCalled();
    expect(screen.getByRole('button')).toBeDisabled();
  });

  it('keeps its label and ignores clicks while loading, and passes axe', async () => {
    const onClick = vi.fn();
    const { container } = renderWithProviders(
      <Button loading onClick={onClick}>
        Save
      </Button>,
      { language },
    );
    const button = screen.getByRole('button', { name: /Save/ });
    expect(button).toHaveAttribute('aria-busy', 'true');
    await userEvent.click(button);
    expect(onClick).not.toHaveBeenCalled();
    expect(await axeViolations(container)).toEqual([]);
  });

  it('primary uses the accent token, danger the danger token, sm is 36px and md 44px', () => {
    renderWithProviders(
      <>
        <Button variant="primary">a</Button>
        <Button variant="danger" size="sm">
          b
        </Button>
      </>,
      { language },
    );
    const [a, b] = screen.getAllByRole('button');
    expect(a?.className).toContain('bg-accent');
    expect(a?.className).toContain('min-h-11');
    expect(b?.className).toContain('bg-danger');
    expect(b?.className).toContain('min-h-9');
  });
});

describe.each(languages)('IconButton (%s)', (language) => {
  it('requires a label that becomes the accessible name, and passes axe', async () => {
    const onClick = vi.fn();
    const { container } = renderWithProviders(<IconButton icon={Search} label="Search" onClick={onClick} />, {
      language,
    });
    await userEvent.click(screen.getByRole('button', { name: 'Search' }));
    expect(onClick).toHaveBeenCalledOnce();
    expect(await axeViolations(container)).toEqual([]);
  });
  it('keeps its hidden tooltip out of layout (display:none until hover or focus)', () => {
    renderWithProviders(<IconButton icon={Search} label="Search" />, { language });
    const tip = screen.getByRole('button', { name: 'Search' }).querySelector('span[aria-hidden="true"]');
    expect(tip).not.toBeNull();
    const classes = (tip as HTMLElement).className.split(/\s+/);
    expect(classes).toContain('hidden');
    expect(classes).toContain('group-hover:block');
    expect(classes).toContain('group-focus-visible:block');
    expect(classes).not.toContain('opacity-0'); // opacity alone still counts toward scrollable overflow
  });
  it('is disabled and focusable states work', async () => {
    renderWithProviders(<IconButton icon={Search} label="Search" disabled />, { language });
    expect(screen.getByRole('button', { name: 'Search' })).toBeDisabled();
  });
});

describe.each(languages)('Spinner (%s)', (language) => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it('shows nothing for the first 400 ms (DESIGN §9), then a status', async () => {
    renderWithProviders(<Spinner />, { language });
    expect(screen.queryByRole('status')).toBeNull();
    act(() => {
      vi.advanceTimersByTime(399);
    });
    expect(screen.queryByRole('status')).toBeNull();
    act(() => {
      vi.advanceTimersByTime(2);
    });
    expect(screen.getByRole('status')).toBeInTheDocument();
  });

  it('passes axe once visible', async () => {
    const { container } = renderWithProviders(<Spinner />, { language });
    act(() => {
      vi.advanceTimersByTime(500);
    });
    vi.useRealTimers();
    expect(await axeViolations(container)).toEqual([]);
  });
});

describe.each(languages)('Skeleton (%s)', (language) => {
  it('is static, hidden from assistive tech and passes axe', async () => {
    const { container } = renderWithProviders(<Skeleton className="h-4 w-20" data-testid="s" />, {
      language,
    });
    const el = screen.getByTestId('s');
    expect(el).toHaveAttribute('aria-hidden', 'true');
    expect(el.className).not.toMatch(/animate|shimmer|pulse/);
    expect(await axeViolations(container)).toEqual([]);
  });
});

describe.each(languages)('ErrorState (%s)', (language) => {
  it('shows translated text, never the server message, and retries', async () => {
    const onRetry = vi.fn();
    const error = new ApiError(503, 'SOURCE_UNAVAILABLE', 'raw upstream text', null);
    const { container } = renderWithProviders(<ErrorState error={error} onRetry={onRetry} />, { language });
    expect(screen.getByRole('alert')).toBeInTheDocument();
    expect(screen.queryByText(/raw upstream text/)).toBeNull();
    await userEvent.click(screen.getByRole('button'));
    expect(onRetry).toHaveBeenCalledOnce();
    expect(await axeViolations(container)).toEqual([]);
  });
  it('has no retry button without onRetry', () => {
    renderWithProviders(<ErrorState error={new ApiError(0, 'NETWORK', '', null)} />, { language });
    expect(screen.queryByRole('button')).toBeNull();
  });
});

describe.each(languages)('EmptyState (%s)', (language) => {
  it('is a sentence and an action, no image', async () => {
    const { container } = renderWithProviders(
      <EmptyState
        title="رفّك فارغ."
        body="أضف عملًا من صفحته بزر «إلى الرف»."
        action={<Button>ابحث</Button>}
      />,
      { language },
    );
    expect(screen.getByText('رفّك فارغ.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'ابحث' })).toBeInTheDocument();
    expect(container.querySelector('img, svg')).toBeNull();
    expect(await axeViolations(container)).toEqual([]);
  });
});

describe.each(languages)('Cover (%s)', (language) => {
  it('renders a lazy image from the covers endpoint in a 2:3 box', async () => {
    const { container } = renderWithProviders(<Cover coverId="c1" title="Vagabond" size="md" />, {
      language,
    });
    const img = screen.getByRole('img', { name: 'Vagabond' });
    expect(img).toHaveAttribute('src', '/api/covers/c1');
    expect(img).toHaveAttribute('loading', 'lazy');
    expect(img.parentElement?.className).toContain('aspect-[2/3]');
    expect(await axeViolations(container)).toEqual([]);
  });

  it('falls back to the title in the reading face when there is no cover', async () => {
    const { container } = renderWithProviders(<Cover coverId={null} title="ثلاثية غرناطة" size="sm" />, {
      language,
    });
    const box = screen.getByRole('img', { name: 'ثلاثية غرناطة' });
    expect(box.tagName).not.toBe('IMG');
    expect(box.className).toContain('font-read');
    expect(box.className).toContain('bg-surface-sunk');
    expect(await axeViolations(container)).toEqual([]);
  });

  it('lift adds the lift and press classes; transitionName sets the view-transition name', () => {
    renderWithProviders(<Cover coverId="c1" title="Vagabond" size="md" lift transitionName="os-cover" />, {
      language,
    });
    const box = screen.getByRole('img', { name: 'Vagabond' }).parentElement as HTMLElement;
    expect(box.className).toContain('os-lift');
    expect(box.className).toContain('os-press');
    expect(box.style.viewTransitionName).toBe('os-cover');
  });

  it('falls back when the image fails to load', () => {
    renderWithProviders(<Cover coverId="broken" title="Siddhartha" size="lg" />, { language });
    act(() => {
      screen.getByRole('img', { name: 'Siddhartha' }).dispatchEvent(new Event('error'));
    });
    expect(screen.getByRole('img', { name: 'Siddhartha' }).tagName).not.toBe('IMG');
  });
});

describe.each(languages)('Avatar (%s)', (language) => {
  it.each(['forest', 'olive', 'clay', 'sky', 'plum', 'sand'] as ProfileColor[])(
    'uses the %s profile colour',
    (color) => {
      renderWithProviders(<Avatar profile={{ ...owner, color }} size="md" data-testid="a" />, { language });
      expect(screen.getByTestId('a').className).toContain(`bg-profile-${color}`);
    },
  );
  it('shows the profile avatar (emoji or two letters) and passes axe', async () => {
    const { container } = renderWithProviders(<Avatar profile={{ ...owner, avatar: 'OM' }} size="lg" />, {
      language,
    });
    expect(screen.getByText('OM')).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
  });
});

describe.each(languages)('ProgressLine (%s)', (language) => {
  it('is a determinate progressbar with a value', async () => {
    const { container } = renderWithProviders(<ProgressLine value={0.4} label="Progress" />, { language });
    const bar = screen.getByRole('progressbar', { name: 'Progress' });
    expect(bar).toHaveAttribute('aria-valuenow', '40');
    expect(await axeViolations(container)).toEqual([]);
  });
  it('is indeterminate with value null (no aria-valuenow)', async () => {
    const { container } = renderWithProviders(<ProgressLine value={null} label="Preparing" />, { language });
    expect(screen.getByRole('progressbar', { name: 'Preparing' })).not.toHaveAttribute('aria-valuenow');
    expect(await axeViolations(container)).toEqual([]);
  });
  it('does not play the fill animation unless animate is set', () => {
    const { container, rerender } = renderWithProviders(<ProgressLine value={0.4} label="p" />, { language });
    expect(container.querySelector('.os-fill')).toBeNull();
    rerender(<ProgressLine value={0.4} label="p" animate />);
    expect(container.querySelector('.os-fill')).not.toBeNull();
  });
  it('clamps out-of-range values', () => {
    renderWithProviders(<ProgressLine value={7} label="x" />, { language });
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '100');
  });
});

describe.each(languages)('Segmented (%s)', (language) => {
  const options = [
    { value: 'a', label: 'Auto' },
    { value: 'rtl', label: 'Right to left' },
    { value: 'ltr', label: 'Left to right' },
  ];
  it('is a radiogroup with the selected option checked, and passes axe', async () => {
    const { container } = renderWithProviders(
      <Segmented label="Direction" options={options} value="rtl" onChange={() => {}} />,
      { language },
    );
    expect(screen.getByRole('radiogroup', { name: 'Direction' })).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'Right to left' })).toBeChecked();
    expect(await axeViolations(container)).toEqual([]);
  });
  it('changes on click', async () => {
    const onChange = vi.fn();
    renderWithProviders(<Segmented label="Direction" options={options} value="a" onChange={onChange} />, {
      language,
    });
    await userEvent.click(screen.getByRole('radio', { name: 'Left to right' }));
    expect(onChange).toHaveBeenLastCalledWith('ltr');
  });
  it('is one tab stop and moves with the arrow keys', async () => {
    const onChange = vi.fn();
    renderWithProviders(<Segmented label="Direction" options={options} value="a" onChange={onChange} />, {
      language,
    });
    expect(screen.getAllByRole('radio').filter((r) => r.tabIndex === 0)).toHaveLength(1);
    await userEvent.tab();
    expect(screen.getByRole('radio', { name: 'Auto' })).toHaveFocus();
    await userEvent.keyboard('{ArrowDown}');
    expect(onChange).toHaveBeenLastCalledWith('rtl');
  });
});
