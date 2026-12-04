import { useEffect, useRef, useState, type ChangeEvent, type DragEvent } from "react";
import { Check, FileText, LoaderCircle, Trash2, UploadCloud, X } from "lucide-react";
import { Card, EmptyState, ErrorState, LoadingState, PageHeader, StatusBadge } from "../components";
import { ApiClientError } from "../services";
import {
  profileService,
  type ConfirmExtractionInput,
} from "../services/profileService";
import type { ProfileSection, ResumeConflict, ResumeRecord } from "../types";

const ALL_SECTIONS: ProfileSection[] = ["profile", "education", "experience", "skills", "projects", "certifications", "achievements"];
const EXTRACTED_SECTIONS = ["education", "experience", "skills", "projects", "certifications", "achievements"] as const;
const MAX_FILE_BYTES = 10 * 1024 * 1024;

function errorText(error: unknown): string {
  return error instanceof ApiClientError ? error.message : "Unable to contact the resume API.";
}

function formatSize(bytes: number | null): string {
  if (!bytes) return "Unknown size";
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`;
}

function displayValue(value: unknown): string {
  if (value === null || value === undefined) return "—";
  return typeof value === "string" ? value : JSON.stringify(value);
}

export function ResumeStudioPage() {
  const inputRef = useRef<HTMLInputElement>(null);
  const [resumes, setResumes] = useState<ResumeRecord[]>([]);
  const [selected, setSelected] = useState<ResumeRecord | null>(null);
  const [selectedSections, setSelectedSections] = useState<ProfileSection[]>(ALL_SECTIONS);
  const [resolutions, setResolutions] = useState<Record<string, unknown>>({});
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busyAction, setBusyAction] = useState(false);

  const refreshResumes = async (selectedId = selected?.id) => {
    const rows = await profileService.listResumes();
    setResumes(rows);
    if (selectedId) {
      const current = rows.find((row) => row.id === selectedId);
      if (current) setSelected(await profileService.getResume(current.id));
      else setSelected(null);
    }
  };

  useEffect(() => {
    let active = true;
    profileService
      .listResumes()
      .then((rows) => {
        if (active) setResumes(rows);
      })
      .catch((cause: unknown) => {
        if (active) setError(errorText(cause));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const acceptFile = async (file?: File) => {
    if (!file) return;
    setError(null);
    setNotice(null);
    const extension = file.name.split(".").pop()?.toLowerCase();
    if (extension !== "pdf" && extension !== "docx") {
      setError("Choose a PDF or DOCX file.");
      return;
    }
    if (file.size > MAX_FILE_BYTES) {
      setError("Resume files must be 10 MB or smaller.");
      return;
    }
    setUploading(true);
    setProgress(0);
    try {
      const uploaded = await profileService.uploadResume(file, ({ loaded, total }) => {
        setProgress(total ? Math.min(100, Math.round((loaded / total) * 100)) : 0);
      });
      setSelected(uploaded);
      setSelectedSections(ALL_SECTIONS);
      setResolutions({});
      await refreshResumes(uploaded.id);
      setNotice("Resume uploaded and parsed. Extracted information is unverified until you confirm it.");
    } catch (cause) {
      setError(errorText(cause));
    } finally {
      setUploading(false);
      setProgress(0);
      if (inputRef.current) inputRef.current.value = "";
    }
  };

  const chooseResume = async (resume: ResumeRecord) => {
    setError(null);
    try {
      setSelected(await profileService.getResume(resume.id));
      setResolutions({});
      setSelectedSections(ALL_SECTIONS);
    } catch (cause) {
      setError(errorText(cause));
    }
  };

  const handleInput = (event: ChangeEvent<HTMLInputElement>) => {
    void acceptFile(event.target.files?.[0]);
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    void acceptFile(event.dataTransfer.files[0]);
  };

  const toggleSection = (section: ProfileSection) => {
    setSelectedSections((current) =>
      current.includes(section)
        ? current.filter((item) => item !== section)
        : [...current, section]
    );
  };

  const selectedConflicts = (selected?.extraction?.conflicts ?? []).filter((conflict) =>
    selectedSections.includes(conflict.section as ProfileSection)
  );
  const unresolved = selectedConflicts.filter((conflict) => !resolutions[conflict.key]);

  const confirmExtraction = async () => {
    if (!selected?.extraction) return;
    setBusyAction(true);
    setError(null);
    try {
      const input: ConfirmExtractionInput = { sections: selectedSections, resolutions };
      await profileService.confirmExtraction(selected.extraction.id, input);
      setNotice("Selected information was added to your master profile as user-confirmed.");
      setSelected(await profileService.getResume(selected.id));
      await refreshResumes();
    } catch (cause) {
      setError(errorText(cause));
    } finally {
      setBusyAction(false);
    }
  };

  const rejectExtraction = async () => {
    if (!selected?.extraction) return;
    setBusyAction(true);
    setError(null);
    try {
      await profileService.rejectExtraction(selected.extraction.id);
      setNotice("The extracted information was rejected and was not imported into your profile.");
      setSelected(await profileService.getResume(selected.id));
      await refreshResumes();
    } catch (cause) {
      setError(errorText(cause));
    } finally {
      setBusyAction(false);
    }
  };

  const deleteResume = async (resume: ResumeRecord) => {
    if (!window.confirm(`Delete ${resume.original_filename ?? resume.title} and its private stored file?`)) return;
    setBusyAction(true);
    setError(null);
    try {
      await profileService.deleteResume(resume.id);
      if (selected?.id === resume.id) setSelected(null);
      setResumes((current) => current.filter((row) => row.id !== resume.id));
      setNotice("Resume and its private stored file were deleted.");
    } catch (cause) {
      setError(errorText(cause));
    } finally {
      setBusyAction(false);
    }
  };

  if (loading) return <LoadingState message="Loading resume history…" />;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Resume Studio"
        description="Upload a resume, review deterministic extraction, then choose what enters your master profile."
        badge="Private uploads"
      />
      {error && <ErrorState title="Resume action failed" message={error} />}
      {notice && <p role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{notice}</p>}

      <div
        onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        className={`rounded-xl border-2 border-dashed p-6 text-center transition sm:p-8 ${dragging ? "border-slate-700 bg-slate-100" : "border-slate-300 bg-white"}`}
      >
        <input ref={inputRef} type="file" accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" onChange={handleInput} className="sr-only" aria-label="Choose a PDF or DOCX resume" />
        {uploading ? (
          <div className="mx-auto max-w-md space-y-3">
            <LoaderCircle className="mx-auto h-8 w-8 animate-spin text-slate-600" />
            <p className="text-sm font-medium text-slate-800">Uploading securely… {progress}%</p>
            <div className="h-2 overflow-hidden rounded-full bg-slate-200"><div className="h-full bg-slate-800 transition-all" style={{ width: `${progress}%` }} /></div>
          </div>
        ) : (
          <>
            <UploadCloud className="mx-auto h-9 w-9 text-slate-500" aria-hidden="true" />
            <p className="mt-3 font-semibold text-slate-900">Drop a resume here or choose a file</p>
            <p className="mt-1 text-sm text-slate-500">PDF or DOCX, up to 10 MB. Files stay in private local storage.</p>
            <button type="button" onClick={() => inputRef.current?.click()} className="mt-4 rounded-lg bg-slate-900 px-4 py-2 text-sm font-semibold text-white hover:bg-slate-700">Choose resume</button>
          </>
        )}
      </div>

      <div className="grid items-start gap-6 xl:grid-cols-[minmax(16rem,0.8fr)_minmax(0,1.6fr)]">
        <Card>
          <div className="mb-4 flex items-center justify-between">
            <h2 className="font-semibold text-slate-900">Resume history</h2>
            <span className="text-xs text-slate-500">{resumes.length} file{resumes.length === 1 ? "" : "s"}</span>
          </div>
          {resumes.length === 0 ? (
            <EmptyState icon={FileText} title="No resumes uploaded" description="Uploaded files and their extraction history will appear here." />
          ) : (
            <ul className="space-y-2">
              {resumes.map((resume) => (
                <li key={resume.id} className={`rounded-lg border p-3 ${selected?.id === resume.id ? "border-slate-500 bg-slate-50" : "border-slate-200"}`}>
                  <div className="flex items-start gap-2">
                    <button type="button" onClick={() => void chooseResume(resume)} className="min-w-0 flex-1 text-left">
                      <span className="block truncate text-sm font-medium text-slate-900">{resume.original_filename ?? resume.title}</span>
                      <span className="mt-1 block text-xs text-slate-500">{formatSize(resume.size_bytes)} · {new Date(resume.created_at).toLocaleDateString()}</span>
                    </button>
                    <StatusBadge label={resume.upload_status.toLowerCase().replaceAll("_", " ")} tone={resume.upload_status === "CONFIRMED" ? "success" : "neutral"} />
                    <button type="button" aria-label={`Delete ${resume.title}`} disabled={busyAction} onClick={() => void deleteResume(resume)} className="rounded p-1 text-slate-500 hover:bg-rose-50 hover:text-rose-700 disabled:opacity-50">
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>

        {selected?.extraction ? (
          <div className="space-y-4">
            <Card>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2 className="font-semibold text-slate-900">Extracted information</h2>
                  <p className="mt-1 text-sm text-slate-500">Parser {selected.extraction.parser_version} · text preserved for traceability</p>
                </div>
                <StatusBadge label={selected.extraction.status.toLowerCase()} tone={selected.extraction.status === "PENDING" ? "neutral" : selected.extraction.status === "CONFIRMED" ? "success" : "error"} />
              </div>
              {selected.extraction.status === "PENDING" ? (
                <>
                  <p className="mt-4 text-sm text-slate-600">Select the sections to import. Every extracted value remains unverified until you confirm this review.</p>
                  <div className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                    {ALL_SECTIONS.map((section) => (
                      <label key={section} className="flex items-center gap-2 rounded-md border border-slate-200 px-3 py-2 text-sm text-slate-700">
                        <input type="checkbox" checked={selectedSections.includes(section)} onChange={() => toggleSection(section)} />
                        {section[0].toUpperCase() + section.slice(1)}
                      </label>
                    ))}
                  </div>

                  <div className="mt-5 space-y-3">
                    {selectedConflicts.map((conflict: ResumeConflict) => (
                      <div key={conflict.key} className="rounded-lg border border-amber-300 bg-amber-50 p-3">
                        <p className="text-sm font-semibold text-amber-950">Conflict: {conflict.section} · {conflict.field}</p>
                        <div className="mt-2 grid gap-2 sm:grid-cols-2">
                          <label className="rounded-md bg-white p-2 text-xs text-slate-600">Current profile
                            <span className="mt-1 block text-sm font-medium text-slate-900">{displayValue(conflict.existing)}</span>
                            <input className="mt-2" type="radio" name={conflict.key} checked={resolutions[conflict.key] === "existing"} onChange={() => setResolutions((current) => ({ ...current, [conflict.key]: "existing" }))} /> Keep current
                          </label>
                          <label className="rounded-md bg-white p-2 text-xs text-slate-600">From this resume
                            <span className="mt-1 block text-sm font-medium text-slate-900">{displayValue(conflict.incoming)}</span>
                            <input className="mt-2" type="radio" name={conflict.key} checked={resolutions[conflict.key] === "incoming"} onChange={() => setResolutions((current) => ({ ...current, [conflict.key]: "incoming" }))} /> Use resume value
                          </label>
                        </div>
                        <label className="mt-2 block rounded-md bg-white p-2 text-xs text-slate-600">
                          Enter a replacement value
                          <input
                            aria-label={`Replacement for ${conflict.field}`}
                            value={typeof resolutions[conflict.key] === "string" && !["existing", "incoming"].includes(resolutions[conflict.key] as string) ? resolutions[conflict.key] as string : ""}
                            onChange={(event) => setResolutions((current) => ({ ...current, [conflict.key]: event.target.value }))}
                            className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1.5 text-sm text-slate-900"
                          />
                        </label>
                      </div>
                    ))}
                    {unresolved.length > 0 && <p className="text-sm text-amber-800">Resolve {unresolved.length} conflict{unresolved.length === 1 ? "" : "s"} before confirming.</p>}
                  </div>

                  <div className="mt-5 space-y-4">
                    <section>
                      <h3 className="text-sm font-semibold text-slate-800">Profile details</h3>
                      <dl className="mt-2 grid gap-2 sm:grid-cols-2">
                        {Object.entries(selected.extraction.structured_data.profile).map(([key, value]) => <div key={key} className="rounded-md bg-slate-50 p-2"><dt className="text-xs text-slate-500">{key.replaceAll("_", " ")}</dt><dd className="text-sm text-slate-900">{value}</dd></div>)}
                        {Object.keys(selected.extraction.structured_data.profile).length === 0 && <p className="text-sm text-slate-500">No profile fields were found.</p>}
                      </dl>
                    </section>
                    {EXTRACTED_SECTIONS.map((section) => {
                      const items = selected.extraction?.structured_data.sections[section] ?? [];
                      return <section key={section}><h3 className="text-sm font-semibold capitalize text-slate-800">{section}</h3>{items.length ? <ul className="mt-2 space-y-1">{items.map((item, index) => (
  <li
    key={index}
    className="rounded-md border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-700"
  >
    {typeof item === "string" ? (
      item
    ) : (
      <div className="space-y-2">
        {Object.entries(item as Record<string, unknown>)
          .filter(([key, value]) =>
            key !== "source_excerpt" &&
            value !== null &&
            value !== undefined &&
            value !== ""
          )
          .map(([key, value]) => (
            <div key={key}>
              <span className="font-medium capitalize text-slate-900">
                {key.replaceAll("_", " ")}
              </span>

              <p className="mt-0.5 whitespace-pre-line">
                {String(value)}
              </p>
            </div>
          ))}
      </div>
    )}
  </li>
))}</ul> : <p className="mt-1 text-sm text-slate-500">No {section} found.</p>}</section>;
                    })}
                  </div>

                  <details className="mt-5 rounded-lg border border-slate-200 p-3">
                    <summary className="cursor-pointer text-sm font-medium text-slate-700">Original extracted text</summary>
                    <pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap break-words text-xs text-slate-600">{selected.extraction.original_text}</pre>
                  </details>
                  <div className="mt-5 flex flex-wrap justify-end gap-2">
                    <button type="button" disabled={busyAction} onClick={() => void rejectExtraction()} className="inline-flex items-center gap-2 rounded-lg border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"><X className="h-4 w-4" /> Reject extraction</button>
                    <button type="button" disabled={busyAction || selectedSections.length === 0 || unresolved.length > 0} onClick={() => void confirmExtraction()} className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-sm font-semibold text-white hover:bg-slate-700 disabled:opacity-50"><Check className="h-4 w-4" /> {busyAction ? "Saving…" : "Confirm selected information"}</button>
                  </div>
                </>
              ) : (
                <p className="mt-4 text-sm text-slate-600">This extraction has been reviewed. Original text remains available above in the stored record.</p>
              )}
            </Card>
          </div>
        ) : (
          <EmptyState icon={FileText} title="Select a resume to review" description="Upload a file or choose an item from your resume history to inspect its extraction." />
        )}
      </div>
    </div>
  );
}
