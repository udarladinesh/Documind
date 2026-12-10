import {
  ArrowRight,
  BookOpenCheck,
  CheckCircle2,
  FileSearch,
  GitCompare,
  Lock,
  MessageSquareQuote,
  Sparkles,
  UploadCloud,
} from 'lucide-react';
import { Link } from 'react-router-dom';
import { Logo } from '../components/common/Logo';
import { useAuth } from '../hooks/useAuth';

const FEATURES = [
  {
    icon: MessageSquareQuote,
    title: 'Grounded Q&A with Citations',
    description:
      'Ask complex questions and receive answers backed by exact source filenames, page numbers, and supporting excerpts.',
  },
  {
    icon: BookOpenCheck,
    title: 'Hierarchical Summarization',
    description:
      'Generate executive summaries, structured key takeaways, and section-by-section breakdowns even for lengthy PDFs.',
  },
  {
    icon: GitCompare,
    title: 'Multi-Document Comparison',
    description:
      'Compare contracts, policies, or research papers side-by-side to uncover shared themes, differences, and conflicts.',
  },
  {
    icon: FileSearch,
    title: 'Interactive PDF Workspace',
    description:
      'Read your PDFs with zoom and page controls while clicking any AI citation to jump straight to the referenced page.',
  },
  {
    icon: Sparkles,
    title: 'Smart Question Suggestions',
    description:
      'Discover high-value questions tailored directly to each document’s content with one-click prompt insertion.',
  },
  {
    icon: Lock,
    title: 'Private User Isolation',
    description:
      'Your documents, vector embeddings, summaries, and chat histories remain strictly scoped to your authenticated workspace.',
  },
];

const STEPS = [
  {
    step: '01',
    icon: UploadCloud,
    title: 'Upload Your PDFs',
    description:
      'Drag and drop reports, policies, or papers. DocuMind extracts pages, splits chunks cleanly, and indexes embeddings.',
  },
  {
    step: '02',
    icon: MessageSquareQuote,
    title: 'Ask, Summarize & Compare',
    description:
      'Query single or multiple documents, inspect structured summaries, or run targeted comparisons in seconds.',
  },
  {
    step: '03',
    icon: CheckCircle2,
    title: 'Verify & Export Insights',
    description:
      'Click page citations to verify answers inside the PDF viewer and export summaries or chats as PDF or TXT.',
  },
];

const BENEFITS = [
  'Eliminates manual page-by-page skimming across dense reports',
  'Reduces hallucination risk with strict context-grounded prompts',
  'Caches summaries in MongoDB for instant repeat access',
  'Preserves follow-up conversation context across multi-turn research',
];

export function LandingPage() {
  const { isAuthenticated } = useAuth();

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      {/* Top Navbar */}
      <header className="sticky top-0 z-40 border-b border-slate-800/70 bg-slate-950/80 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 sm:px-6">
          <Link to="/">
            <Logo />
          </Link>

          <nav className="hidden items-center gap-7 text-sm text-slate-300 md:flex">
            <a href="#features" className="transition hover:text-white">
              Features
            </a>
            <a href="#how-it-works" className="transition hover:text-white">
              How It Works
            </a>
            <a href="#benefits" className="transition hover:text-white">
              Benefits
            </a>
          </nav>

          <div className="flex items-center gap-3">
            {isAuthenticated ? (
              <Link
                to="/dashboard"
                className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-indigo-500"
              >
                Open Dashboard
                <ArrowRight className="h-4 w-4" />
              </Link>
            ) : (
              <>
                <Link
                  to="/login"
                  className="rounded-xl px-3.5 py-2 text-sm font-medium text-slate-300 transition hover:bg-slate-800/70 hover:text-white"
                >
                  Sign In
                </Link>
                <Link
                  to="/register"
                  className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-2 text-sm font-medium text-white shadow-lg shadow-indigo-500/20 transition hover:from-indigo-500 hover:to-violet-500"
                >
                  Get Started
                  <ArrowRight className="h-4 w-4" />
                </Link>
              </>
            )}
          </div>
        </div>
      </header>

      {/* Hero Section */}
      <section className="relative overflow-hidden border-b border-slate-800/70 py-20 sm:py-28">
        <div className="pointer-events-none absolute inset-x-0 top-0 -z-0 flex justify-center">
          <div className="h-72 w-[42rem] rounded-full bg-indigo-600/15 blur-3xl" />
        </div>

        <div className="relative z-10 mx-auto max-w-6xl px-4 sm:px-6">
          <div className="mx-auto max-w-3xl text-center">
            <div className="mb-6 inline-flex items-center gap-2 rounded-full border border-indigo-500/30 bg-indigo-500/10 px-3.5 py-1 text-xs font-medium text-indigo-300">
              <Sparkles className="h-3.5 w-3.5 text-cyan-400" />
              AI-Powered PDF Document Intelligence
            </div>
            <h1 className="text-4xl font-bold tracking-tight text-white sm:text-5xl lg:text-6xl">
              Turn Dense PDFs into{' '}
              <span className="bg-gradient-to-r from-indigo-400 via-violet-400 to-cyan-400 bg-clip-text text-transparent">
                Verified Answers
              </span>
            </h1>
            <p className="mt-6 text-base leading-relaxed text-slate-300 sm:text-lg">
              DocuMind combines semantic vector search, Google Gemini reasoning, and an
              interactive PDF workspace so you can summarize reports, compare policies,
              and verify every answer down to the exact page.
            </p>

            <div className="mt-9 flex flex-col items-center justify-center gap-3 sm:flex-row">
              <Link
                to={isAuthenticated ? '/dashboard' : '/register'}
                className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-6 py-3 text-sm font-semibold text-white shadow-lg shadow-indigo-500/25 transition hover:from-indigo-500 hover:to-violet-500 sm:w-auto"
              >
                {isAuthenticated ? 'Go to Dashboard' : 'Get Started'}
                <ArrowRight className="h-4 w-4" />
              </Link>
              <a
                href="#how-it-works"
                className="inline-flex w-full items-center justify-center rounded-xl border border-slate-700 bg-slate-900/70 px-6 py-3 text-sm font-semibold text-slate-200 transition hover:border-slate-600 hover:bg-slate-800 sm:w-auto"
              >
                See How It Works
              </a>
            </div>
          </div>

          {/* Product Preview Mock */}
          <div className="mx-auto mt-14 max-w-4xl rounded-2xl border border-slate-800 bg-slate-900/70 p-4 shadow-2xl sm:p-6">
            <div className="grid gap-4 md:grid-cols-2">
              <div className="rounded-xl border border-slate-800 bg-slate-950/90 p-4">
                <div className="mb-3 flex items-center justify-between text-xs text-slate-400">
                  <span className="font-medium text-slate-200">
                    Q4_Security_Policy.pdf
                  </span>
                  <span className="rounded-md bg-slate-800 px-2 py-0.5 text-cyan-300">
                    Page 4 of 12
                  </span>
                </div>
                <div className="space-y-2 text-xs leading-relaxed text-slate-400">
                  <div className="rounded-lg border border-cyan-500/30 bg-cyan-500/10 p-3 text-slate-200">
                    “All remote engineering workstations must enforce hardware MFA and
                    full-disk encryption prior to accessing production clusters.”
                  </div>
                  <p className="px-1">
                    Annual compliance audits are conducted each November to verify
                    adherence across regional offices.
                  </p>
                </div>
              </div>

              <div className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-950/90 p-4">
                <div className="space-y-3">
                  <div className="ml-auto max-w-[85%] rounded-xl bg-indigo-600/25 px-3.5 py-2 text-xs text-indigo-100 ring-1 ring-indigo-500/30">
                    What are the security requirements for remote workstations?
                  </div>
                  <div className="rounded-xl border border-slate-800 bg-slate-900/90 px-3.5 py-2.5 text-xs leading-relaxed text-slate-200">
                    Remote workstations require hardware MFA and full-disk encryption
                    before accessing production clusters.
                    <div className="mt-2.5 flex flex-wrap gap-1.5">
                      <span className="inline-flex items-center gap-1 rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 text-[11px] text-cyan-300">
                        Q4_Security_Policy.pdf · p. 4
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Features Grid */}
      <section id="features" className="py-20">
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <div className="mx-auto max-w-2xl text-center">
            <h2 className="text-2xl font-bold text-white sm:text-3xl">
              Everything you need for high-trust document analysis
            </h2>
            <p className="mt-3 text-sm text-slate-400 sm:text-base">
              Built with LangChain LCEL, ChromaDB, and Gemini for accurate, traceable
              insights.
            </p>
          </div>

          <div className="mt-12 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map(({ icon: Icon, title, description }) => (
              <div
                key={title}
                className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-6 transition hover:border-indigo-500/40 hover:bg-slate-900/80"
              >
                <div className="mb-4 flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-500/10 text-indigo-400">
                  <Icon className="h-5 w-5" />
                </div>
                <h3 className="text-base font-semibold text-white">{title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-slate-400">
                  {description}
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* How It Works */}
      <section id="how-it-works" className="border-y border-slate-800/70 bg-slate-900/30 py-20">
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <div className="mx-auto max-w-2xl text-center">
            <h2 className="text-2xl font-bold text-white sm:text-3xl">
              From raw PDF to actionable answers in three steps
            </h2>
          </div>

          <div className="mt-12 grid gap-6 md:grid-cols-3">
            {STEPS.map(({ step, icon: Icon, title, description }) => (
              <div
                key={step}
                className="relative rounded-2xl border border-slate-800 bg-slate-950/80 p-6"
              >
                <div className="mb-4 flex items-center justify-between">
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-violet-500/15 text-violet-300">
                    <Icon className="h-5 w-5" />
                  </div>
                  <span className="text-xs font-bold tracking-widest text-slate-500">
                    STEP {step}
                  </span>
                </div>
                <h3 className="text-base font-semibold text-white">{title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-slate-400">
                  {description}
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Benefits */}
      <section id="benefits" className="py-20">
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <div className="grid items-center gap-10 rounded-3xl border border-slate-800 bg-slate-900/60 p-8 sm:p-12 lg:grid-cols-2">
            <div>
              <h2 className="text-2xl font-bold text-white sm:text-3xl">
                Designed for clarity, speed, and verifiability
              </h2>
              <p className="mt-3 text-sm leading-relaxed text-slate-400 sm:text-base">
                Instead of generic chat answers, DocuMind keeps every claim anchored to
                retrieved chunks and exact page references.
              </p>
              <div className="mt-6">
                <Link
                  to={isAuthenticated ? '/dashboard' : '/register'}
                  className="inline-flex items-center gap-2 rounded-xl bg-cyan-500 px-5 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-cyan-400"
                >
                  Start Analyzing PDFs
                  <ArrowRight className="h-4 w-4" />
                </Link>
              </div>
            </div>

            <ul className="space-y-3.5">
              {BENEFITS.map((item) => (
                <li
                  key={item}
                  className="flex items-start gap-3 rounded-xl border border-slate-800/80 bg-slate-950/70 px-4 py-3 text-sm text-slate-200"
                >
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-cyan-400" />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-slate-800/80 py-8">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-4 px-4 text-xs text-slate-500 sm:flex-row sm:px-6">
          <Logo size="sm" />
          <p>DocuMind — AI-Powered Document Intelligence Platform</p>
        </div>
      </footer>
    </div>
  );
}
