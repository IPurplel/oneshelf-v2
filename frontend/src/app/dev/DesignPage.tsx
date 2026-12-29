// /dev/design: every component in every state, in both languages and themes. Dev builds only (routes.tsx);
// this is the screenshot source for the DESIGN.md §14 review. ?lang=ar|en&theme=light|dark picks the variant.
import { ChevronRight, Search, Settings } from 'lucide-react';
import { type CSSProperties, useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router';
import { ApiError } from '../../api/client';
import type { ErrorCode, ProfileColor, UiLanguage } from '../../api/types';
import { Avatar } from '../../components/Avatar';
import { BookTile } from '../../components/BookTile';
import { Button } from '../../components/Button';
import { Chip } from '../../components/Chip';
import { Cover } from '../../components/Cover';
import { COVER_GRID } from '../../components/coverGrid';
import { Dialog } from '../../components/Dialog';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { Field } from '../../components/Field';
import { IconButton } from '../../components/IconButton';
import { PageHeader } from '../../components/PageHeader';
import { PlaceLine } from '../../components/PlaceLine';
import { ProgressLine } from '../../components/ProgressLine';
import { SearchField } from '../../components/SearchField';
import { SectionHeader } from '../../components/SectionHeader';
import { Segmented } from '../../components/Segmented';
import { Sheet } from '../../components/Sheet';
import { Skeleton } from '../../components/Skeleton';
import { Spinner } from '../../components/Spinner';
import { I18nProvider } from '../../i18n';

const COPY = {
  ar: {
    title: 'نظام التصميم',
    language: 'اللغة',
    theme: 'المظهر',
    light: 'فاتح',
    dark: 'داكن',
    typography: 'الخطوط',
    colour: 'الألوان',
    buttons: 'الأزرار',
    iconButtons: 'أزرار الأيقونات',
    states: 'الحالات',
    covers: 'الأغلفة والأفاتار',
    feedback: 'التحميل والخطأ والفراغ',
    overlays: 'النوافذ',
    controls: 'عناصر التحكم',
    shelf: 'الرف وأول الصفحة',
    shelfTitle: 'رفّي',
    searchClear: 'مسح',
    primary: 'ابدأ القراءة',
    secondary: 'إلى الرف',
    quiet: 'المزيد',
    danger: 'إزالة',
    disabled: 'معطّل',
    loading: 'جارٍ الحفظ',
    searchLabel: 'بحث',
    settingsLabel: 'الإعدادات',
    next: 'الفصل التالي',
    uiSample: 'تابع القراءة',
    readSample: 'ثلاثية غرناطة',
    body: 'ابحث في العاشق وMangaDex ونور بوك وغوتنبرغ، أو الصق رابط عمل.',
    emptyTitle: 'رفّك فارغ.',
    emptyBody: 'أضف عملًا من صفحته بزر «إلى الرف».',
    emptyAction: 'ابحث',
    openDialog: 'افتح نافذة',
    openSheet: 'افتح لوحة سفلية',
    dialogTitle: 'أدخل رمز سارة',
    dialogBody: 'من أربع إلى ثماني خانات.',
    dir: 'الاتجاه',
    auto: 'تلقائي',
    rtl: 'من اليمين',
    ltr: 'من اليسار',
    progress: 'التقدّم',
    preparing: 'نجهّز الكتاب',
    skeleton: 'هيكل التحميل (ثابت، بلا وميض)',
    focus: 'حلقة التركيز: اضغط Tab',
    organise: 'التنظيم (المرحلة 5)',
    tagSample: 'خيال',
    removeTag: 'إزالة الوسم خيال',
    fieldName: 'اسم المجموعة',
    fieldHint: 'حتى 60 حرفًا',
    fieldNote: 'ملاحظة',
    fieldError: 'تستخدم هذا الاسم من قبل. اختر اسمًا مختلفًا.',
    highlight: 'تمييز في نص القراءة',
    motion: 'الحركة (§6.1)',
    motionPress: 'ضغط',
    motionLift: 'رفع الغلاف',
    motionPop: 'نقرة نجاح',
    motionBreathe: 'هيكل يتنفس',
    motionFill: 'امتلاء التقدّم',
    motionTint: 'لون الغلاف',
    motionTitle: 'برسيرك',
  },
  en: {
    title: 'Design system',
    language: 'Language',
    theme: 'Theme',
    light: 'Light',
    dark: 'Dark',
    typography: 'Typography',
    colour: 'Colour',
    buttons: 'Buttons',
    iconButtons: 'Icon buttons',
    states: 'States',
    covers: 'Covers and avatars',
    feedback: 'Loading, error and empty',
    overlays: 'Overlays',
    controls: 'Controls',
    shelf: 'The shelf and the head of a page',
    shelfTitle: 'My shelf',
    searchClear: 'Clear',
    primary: 'Start reading',
    secondary: 'Add to shelf',
    quiet: 'More',
    danger: 'Remove',
    disabled: 'Disabled',
    loading: 'Saving',
    searchLabel: 'Search',
    settingsLabel: 'Settings',
    next: 'Next chapter',
    uiSample: 'Continue reading',
    readSample: 'The Left Hand of Darkness',
    body: 'Search 3asq, MangaDex, Noor Book and Project Gutenberg, or paste a link to a work.',
    emptyTitle: 'Your shelf is empty.',
    emptyBody: 'Add a work from its page with “Add to shelf”.',
    emptyAction: 'Search',
    openDialog: 'Open dialog',
    openSheet: 'Open sheet',
    dialogTitle: "Enter Sara's PIN",
    dialogBody: 'Four to eight digits.',
    dir: 'Direction',
    auto: 'Auto',
    rtl: 'Right to left',
    ltr: 'Left to right',
    progress: 'Progress',
    preparing: 'Preparing the book',
    skeleton: 'Skeleton (static, no shimmer)',
    focus: 'Focus ring: press Tab',
    organise: 'Organise (phase 5)',
    tagSample: 'Fantasy',
    removeTag: 'Remove tag Fantasy',
    fieldName: 'Collection name',
    fieldHint: 'Up to 60 characters',
    fieldNote: 'Note',
    fieldError: 'You already use this name. Choose a different one.',
    highlight: 'A highlight in reading text',
    motion: 'Motion (§6.1)',
    motionPress: 'Press',
    motionLift: 'Cover lift',
    motionPop: 'Success bump',
    motionBreathe: 'Breathing skeleton',
    motionFill: 'Progress fill',
    motionTint: 'Cover tint',
    motionTitle: 'Berserk',
  },
} as const;

const TOKEN_SWATCHES = [
  ['bg', 'bg-bg'],
  ['surface', 'bg-surface'],
  ['surface-sunk', 'bg-surface-sunk'],
  ['text', 'bg-text'],
  ['text-muted', 'bg-text-muted'],
  ['border-strong', 'bg-border-strong'],
  ['fill', 'bg-fill'],
  ['fill-strong', 'bg-fill-strong'],
  ['accent', 'bg-accent'],
  ['success', 'bg-success'],
  ['warning', 'bg-warning'],
  ['danger', 'bg-danger'],
] as const;
const TEXT_SIZES = [
  ['caption', 'text-caption'],
  ['small', 'text-small'],
  ['body', 'text-body'],
  ['lead', 'text-lead'],
  ['title-3', 'text-title-3'],
  ['title-2', 'text-title-2'],
  ['title-1', 'text-title-1'],
  ['display', 'text-display'],
] as const;
const COLORS: ProfileColor[] = ['forest', 'olive', 'clay', 'sky', 'plum', 'sand'];
const ERRORS: ErrorCode[] = ['SOURCE_UNAVAILABLE', 'SOURCE_RATE_LIMITED', 'BOOK_INVALID', 'PIN_LOCKED'];

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="border-t border-border py-6">
      <h2 className="mb-4 text-title-3">{title}</h2>
      <div className="flex flex-col gap-5">{children}</div>
    </section>
  );
}
const Row = ({ children }: { children: React.ReactNode }) => (
  <div className="flex flex-wrap items-center gap-3">{children}</div>
);

function Page({
  language,
  onLanguage,
  theme,
  onTheme,
}: {
  language: UiLanguage;
  onLanguage: (l: UiLanguage) => void;
  theme: 'light' | 'dark';
  onTheme: (t: 'light' | 'dark') => void;
}) {
  const c = COPY[language];
  const [dialog, setDialog] = useState(false);
  const [sheet, setSheet] = useState(false);
  const [direction, setDirection] = useState<'auto' | 'rtl' | 'ltr'>('auto');
  const sheetFocus = useRef<HTMLButtonElement>(null);

  return (
    <main className="mx-auto max-w-4xl px-4 pb-16 pt-6 sm:px-6 lg:px-8">
      <h1 className="text-title-2">{c.title}</h1>
      <div className="mt-4 flex flex-wrap gap-5 pb-6">
        <Segmented
          label={c.language}
          value={language}
          onChange={onLanguage}
          options={[
            { value: 'ar', label: 'العربية' },
            { value: 'en', label: 'English' },
          ]}
        />
        <Segmented
          label={c.theme}
          value={theme}
          onChange={onTheme}
          options={[
            { value: 'light', label: c.light },
            { value: 'dark', label: c.dark },
          ]}
        />
      </div>

      <Section title={c.typography}>
        <p className="text-body">{c.body}</p>
        <div className="flex flex-col gap-2">
          {TEXT_SIZES.map(([name, cls]) => (
            <p key={name} className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
              <span className="w-full shrink-0 text-caption text-text-muted sm:w-20">
                <bdi>{name}</bdi>
              </span>
              <span className={`${cls} font-medium`}>{c.uiSample}</span>
              <span className={`${cls} font-title font-semibold`}>
                <bdi>{c.readSample}</bdi>
              </span>
              <span className={`${cls} font-read`}>
                <bdi>{c.readSample}</bdi>
              </span>
            </p>
          ))}
        </div>
      </Section>

      <Section title={c.colour}>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
          {TOKEN_SWATCHES.map(([name, cls]) => (
            <div key={name} className="flex flex-col gap-1">
              <span className={`h-10 rounded-control border border-border ${cls}`} />
              <span className="text-caption text-text-muted">
                <bdi dir="ltr">{name}</bdi>
              </span>
            </div>
          ))}
        </div>
      </Section>

      <Section title={c.buttons}>
        {(['primary', 'secondary', 'quiet', 'danger'] as const).map((variant) => (
          <Row key={variant}>
            <Button variant={variant}>{c[variant]}</Button>
            <Button variant={variant} icon={Search}>
              {c.searchLabel}
            </Button>
            <Button variant={variant} disabled>
              {c.disabled}
            </Button>
            <Button variant={variant} loading>
              {c.loading}
            </Button>
            <Button variant={variant} size="sm">
              {c[variant]}
            </Button>
          </Row>
        ))}
        <Row>
          <span className="text-small text-text-muted">{c.focus}</span>
          <Button>{c.next}</Button>
        </Row>
      </Section>

      <Section title={c.iconButtons}>
        <Row>
          <IconButton icon={Search} label={c.searchLabel} />
          <IconButton icon={Settings} label={c.settingsLabel} />
          <IconButton icon={ChevronRight} label={c.next} mirrorInRtl />
          <IconButton icon={Search} label={c.disabled} disabled />
        </Row>
      </Section>

      <Section title={c.covers}>
        <Row>
          <Cover coverId="demo-sm" title={c.readSample} size="sm" />
          <Cover coverId="demo-md" title={c.readSample} size="md" />
          <div className="w-30">
            <Cover coverId={null} title="Vagabond" size="lg" />
          </div>
          <div className="w-30">
            <Cover coverId={null} title="العاشق: الجزء الأول" size="lg" />
          </div>
        </Row>
        <Row>
          {COLORS.map((color, i) => (
            <Avatar
              key={color}
              profile={{ color, avatar: ['SA', 'OM', 'LN', 'سا', 'خا', 'NA'][i] as string }}
              size="md"
            />
          ))}
          <Avatar profile={{ color: 'forest', avatar: 'SA' }} size="sm" />
          <Avatar profile={{ color: 'sky', avatar: 'OM' }} size="lg" />
        </Row>
      </Section>

      <Section title={c.shelf}>
        <div className="flex max-w-prose flex-col gap-6">
          {[0.08, 0.55, 1].map((at) => (
            <PlaceLine key={at} value={at} label={c.progress} />
          ))}
        </div>
        <ShelfDemo c={c} />
      </Section>

      <Section title={c.feedback}>
        <Row>
          <Spinner delayMs={0} />
        </Row>
        <div className="flex flex-col gap-2">
          <span className="text-small text-text-muted">{c.skeleton}</span>
          <div className="flex gap-3">
            <Skeleton className="aspect-[2/3] w-28" />
            <div className="flex flex-1 flex-col gap-2">
              <Skeleton className="h-5 w-2/3" />
              <Skeleton className="h-4 w-1/3" />
            </div>
          </div>
        </div>
        {ERRORS.map((code) => (
          <ErrorState
            key={code}
            error={
              new ApiError(503, code, '', {
                type: '',
                title: '',
                status: 503,
                code,
                detail: '',
                retry_after: 300,
              })
            }
            vars={{ source: 'MangaDex' }}
            onRetry={() => {}}
          />
        ))}
        <EmptyState
          title={c.emptyTitle}
          body={c.emptyBody}
          action={<Button variant="primary">{c.emptyAction}</Button>}
        />
      </Section>

      <Section title={c.organise}>
        <OrganiseDemo c={c} />
      </Section>

      <Section title={c.controls}>
        <Segmented
          label={c.dir}
          value={direction}
          onChange={setDirection}
          options={[
            { value: 'auto', label: c.auto },
            { value: 'rtl', label: c.rtl },
            { value: 'ltr', label: c.ltr },
          ]}
        />
        <div className="flex max-w-md flex-col gap-4">
          <ProgressLine value={0} label={c.progress} />
          <ProgressLine value={0.4} label={c.progress} />
          <ProgressLine value={1} label={c.progress} />
          <ProgressLine value={null} label={c.preparing} />
        </div>
      </Section>

      <Section title={c.motion}>
        <Row>
          <Button className="os-press">{c.motionPress}</Button>
          <div className="w-28 os-lift">
            <Cover coverId={null} title={c.motionTitle} size="lg" />
          </div>
          <span className="os-pop inline-flex size-11 items-center justify-center rounded-control bg-surface-sunk text-accent">
            <Search aria-hidden="true" size={20} />
          </span>
          <Skeleton className="os-breathe aspect-[2/3] w-28" />
        </Row>
        <div className="flex max-w-md flex-col gap-4">
          <div className="h-1 bg-surface-sunk">
            <div className="os-fill h-1 w-2/5 bg-accent" />
          </div>
          <div
            className="os-tint rounded-control p-4 text-body"
            style={{ '--cover-tint': '158 63 28' } as CSSProperties}
          >
            {c.motionTint}: <bdi>{c.motionTitle}</bdi>
          </div>
        </div>
      </Section>

      <Section title={c.overlays}>
        <Row>
          <Button onClick={() => setDialog(true)}>{c.openDialog}</Button>
          <Button onClick={() => setSheet(true)}>{c.openSheet}</Button>
        </Row>
        <Dialog
          open={dialog}
          onClose={() => setDialog(false)}
          title={c.dialogTitle}
          description={c.dialogBody}
        >
          <Button variant="primary" onClick={() => setDialog(false)}>
            {c.next}
          </Button>
        </Dialog>
        <Sheet
          open={sheet}
          onClose={() => setSheet(false)}
          title={c.dialogTitle}
          description={c.dialogBody}
          initialFocus={sheetFocus}
        >
          <Button ref={sheetFocus} variant="primary" onClick={() => setSheet(false)}>
            {c.next}
          </Button>
        </Sheet>
      </Section>
    </main>
  );
}

export default function DesignPage() {
  const [params, setParams] = useSearchParams();
  const language: UiLanguage = params.get('lang') === 'en' ? 'en' : 'ar';
  const theme = params.get('theme') === 'dark' ? 'dark' : 'light';
  const set = (key: string, value: string) =>
    setParams(
      (p) => {
        p.set(key, value);
        return p;
      },
      { replace: true },
    );

  // Passive effect: runs after the app-level provider's layout effect, so this page wins for lang/dir/theme.
  useEffect(() => {
    const root = document.documentElement;
    root.lang = language;
    root.dir = language === 'ar' ? 'rtl' : 'ltr';
    root.dataset.theme = theme;
  }, [language, theme]);

  return (
    <I18nProvider language={language}>
      <Page
        language={language}
        onLanguage={(l) => set('lang', l)}
        theme={theme}
        onTheme={(t) => set('theme', t)}
      />
    </I18nProvider>
  );
}

type Copy = (typeof COPY)[keyof typeof COPY];

/** PageHeader, SearchField, SectionHeader and BookTile in the shelf's grid. */
function ShelfDemo({ c }: { c: Copy }) {
  const [query, setQuery] = useState('');
  return (
    <>
      <PageHeader title={c.shelfTitle} actions={<IconButton icon={Settings} label={c.settingsLabel} />} />
      <SearchField label={c.searchLabel} value={query} onChange={setQuery} clearLabel={c.searchClear} />
      <SectionHeader id="design-shelf" title={c.uiSample} count={3} />
      <ul className={COVER_GRID}>
        {[
          { title: c.readSample, fraction: 0.4, caption: c.next },
          { title: c.motionTitle, fraction: null, newUnits: 3 },
          { title: 'Vagabond', fraction: 1 },
        ].map((book) => (
          <li key={book.title}>
            <BookTile to="/dev/design" coverId={null} {...book} />
          </li>
        ))}
      </ul>
    </>
  );
}

/** Phase-5 components: Chip (toggle and removable), Field (input, textarea, error) and the reading highlight. */
function OrganiseDemo({ c }: { c: Copy }) {
  const [on, setOn] = useState(true);
  const [name, setName] = useState('');
  const [note, setNote] = useState('');
  return (
    <>
      <Row>
        <Chip label={c.tagSample} selected={on} onToggle={() => setOn(!on)} />
        <Chip label="Isekai" selected={false} onToggle={() => {}} />
        <Chip label={c.tagSample} onRemove={() => {}} removeLabel={c.removeTag} />
        <Chip label="One Piece" />
      </Row>
      <div className="flex max-w-md flex-col gap-4">
        <Field label={c.fieldName} value={name} onChange={setName} hint={c.fieldHint} maxLength={60} />
        <Field label={c.fieldName} value="ون بيس" onChange={() => {}} error={c.fieldError} />
        <Field label={c.fieldNote} value={note} onChange={setNote} multiline rows={4} />
      </div>
      <p className="max-w-md bg-reading-bg p-4 font-read text-reading-text">
        {c.body}{' '}
        <mark className="bg-reading-highlight text-reading-text underline decoration-reading-muted underline-offset-4">
          {c.highlight}
        </mark>
      </p>
    </>
  );
}
