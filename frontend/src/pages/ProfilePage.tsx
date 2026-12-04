import { useEffect, useState } from "react";
import { Plus, Save, Trash2, User } from "lucide-react";
import { Card, ErrorState, LoadingState, PageHeader, StatusBadge } from "../components";
import { ApiClientError } from "../services";
import { PROFILE_SECTIONS, profileService, type SkillInput } from "../services/profileService";
import type { ItemSection, MasterProfile, ProfileItem, ProfileSkill } from "../types";

const emptySections = (): Record<ItemSection, ProfileItem[]> => ({
  education: [],
  experience: [],
  projects: [],
  certifications: [],
  achievements: [],
});

function errorText(error: unknown): string {
  return error instanceof ApiClientError ? error.message : "Unable to contact the profile API.";
}

function titleCase(value: string): string {
  return value[0].toUpperCase() + value.slice(1);
}

export function ProfilePage() {
  const [profile, setProfile] = useState<MasterProfile | null>(null);
  const [fields, setFields] = useState({
    full_name: "",
    email: "",
    phone: "",
    headline: "",
    summary: "",
    location_city: "",
    location_state: "",
    country: "India",
    preferred_locations: "",
    work_authorization: "",
    notice_period_days: "",
    years_of_experience: "",
    current_ctc_inr: "",
    expected_ctc_inr: "",
  });
  const [sections, setSections] = useState<Record<ItemSection, ProfileItem[]>>(emptySections);
  const [links, setLinks] = useState({ linkedin: "", github: "", portfolio: "" });
  const [skills, setSkills] = useState<ProfileSkill[]>([]);
  const [loading, setLoading] = useState(true);
  const [savingProfile, setSavingProfile] = useState(false);
  const [savingSkills, setSavingSkills] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const applyProfile = (value: MasterProfile | null) => {
    setProfile(value);
    if (!value) {
      setSections(emptySections());
      setSkills([]);
      return;
    }
    setFields({
      full_name: value.full_name ?? "",
      email: value.email ?? "",
      phone: value.phone ?? "",
      headline: value.headline ?? "",
      summary: value.summary ?? "",
      location_city: value.location_city ?? "",
      location_state: value.location_state ?? "",
      country: value.country || "India",
      preferred_locations: value.preferred_locations.join(", "),
      work_authorization: value.work_authorization ?? "",
      notice_period_days: value.notice_period_days?.toString() ?? "",
      years_of_experience: value.years_of_experience?.toString() ?? "",
      current_ctc_inr: value.current_ctc_inr?.toString() ?? "",
      expected_ctc_inr: value.expected_ctc_inr?.toString() ?? "",
    });
    setLinks({
      linkedin: value.links.linkedin ?? "",
      github: value.links.github ?? "",
      portfolio: value.links.portfolio ?? "",
    });
    setSections(value.sections ?? emptySections());
    setSkills(value.skills ?? []);
  };

  useEffect(() => {
    let active = true;
    profileService
      .getProfile()
      .then((value) => {
        if (active) applyProfile(value);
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

  const updateField = (name: keyof typeof fields, value: string) =>
    setFields((current) => ({ ...current, [name]: value }));

  const saveProfile = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSavingProfile(true);
    setError(null);
    setNotice(null);
    try {
      const parsedNumber = (value: string) => (value.trim() ? Number(value) : null);
      const updated = await profileService.updateProfile({
        full_name: fields.full_name || null,
        email: fields.email || null,
        phone: fields.phone || null,
        headline: fields.headline || null,
        summary: fields.summary || null,
        location_city: fields.location_city || null,
        location_state: fields.location_state || null,
        country: fields.country || "India",
        preferred_locations: fields.preferred_locations.split(",").map((item) => item.trim()).filter(Boolean),
        links: Object.fromEntries(Object.entries(links).filter(([, value]) => value.trim())),
        work_authorization: fields.work_authorization || null,
        notice_period_days: parsedNumber(fields.notice_period_days),
        years_of_experience: parsedNumber(fields.years_of_experience),
        current_ctc_inr: parsedNumber(fields.current_ctc_inr),
        expected_ctc_inr: parsedNumber(fields.expected_ctc_inr),
        ...Object.fromEntries(
          PROFILE_SECTIONS.map((section) => [
            section,
            sections[section]
              .filter((item) => Object.values(item.data).some((part) => part?.trim()))
              .map((item) => ({ data: item.data })),
          ])
        ),
      });
      applyProfile(updated);
      setNotice("Profile saved. Changes are marked as manually entered and verified.");
    } catch (cause) {
      setError(errorText(cause));
    } finally {
      setSavingProfile(false);
    }
  };

  const saveSkills = async () => {
    setSavingSkills(true);
    setError(null);
    setNotice(null);
    try {
      const input: SkillInput[] = skills.map((skill) => ({
        name: skill.name,
        proficiency_level: skill.proficiency_level,
        years_experience: skill.years_experience,
        is_primary: skill.is_primary,
      }));
      const updated = await profileService.updateSkills(input);
      applyProfile(updated);
      setNotice("Skills saved.");
    } catch (cause) {
      setError(errorText(cause));
    } finally {
      setSavingSkills(false);
    }
  };

  const editSectionItem = (
    section: ItemSection,
    index: number,
    field: string,
    value: string
  ) => {
    setSections((current) => ({
      ...current,
      [section]: current[section].map((item, itemIndex) =>
        itemIndex === index
          ? { ...item, data: { ...item.data, [field]: value } }
          : item
      ),
    }));
  };

  const addSectionItem = (section: ItemSection) => {
    const draft: ProfileItem = {
      id: `draft-${Date.now()}`,
      section_type: section,
      data: { title: "", organization: "", details: "" },
      source_type: "MANUAL",
      verification_status: "VERIFIED",
      source_resume_id: null,
      created_at: "",
      updated_at: "",
    };
    setSections((current) => ({ ...current, [section]: [...current[section], draft] }));
  };

  if (loading) return <LoadingState message="Loading your master profile…" />;
  if (error && !profile) {
    return <ErrorState title="Profile unavailable" message={error} />;
  }

  const textInput = (name: keyof typeof fields, label: string, type = "text") => (
    <label className="block space-y-1 text-sm" key={name}>
      <span className="font-medium text-slate-700">{label}</span>
      <input
        type={type}
        value={fields[name]}
        onChange={(event) => updateField(name, event.target.value)}
        className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900 outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200"
      />
    </label>
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="My Profile"
        description="Maintain the verified professional profile used by future matching and resume tools."
        badge={profile ? "Master profile" : "Not configured"}
      />
      {error && <ErrorState title="Save failed" message={error} />}
      {notice && (
        <p role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {notice}
        </p>
      )}

      <form onSubmit={saveProfile} className="space-y-6">
        <Card>
          <div className="mb-4 flex items-center justify-between gap-3">
            <div>
              <h2 className="font-semibold text-slate-900">Contact and preferences</h2>
              <p className="mt-1 text-sm text-slate-500">Only information you enter or confirm is saved to the master profile.</p>
            </div>
            <User className="h-5 w-5 text-slate-400" aria-hidden="true" />
          </div>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {textInput("full_name", "Full name")}
            {textInput("email", "Email", "email")}
            {textInput("phone", "Phone", "tel")}
            {textInput("headline", "Professional headline")}
            {textInput("location_city", "City")}
            {textInput("location_state", "State")}
            {textInput("country", "Country")}
            {textInput("preferred_locations", "Preferred locations (comma separated)")}
            {textInput("work_authorization", "Work authorization")}
            {textInput("notice_period_days", "Notice period (days)", "number")}
            {textInput("years_of_experience", "Years of experience", "number")}
            {textInput("current_ctc_inr", "Current CTC (INR)", "number")}
            {textInput("expected_ctc_inr", "Expected CTC (INR)", "number")}
          </div>
          <label className="mt-4 block space-y-1 text-sm">
            <span className="font-medium text-slate-700">Professional summary</span>
            <textarea
              rows={4}
              value={fields.summary}
              onChange={(event) => updateField("summary", event.target.value)}
              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200"
            />
          </label>
          <div className="mt-4 grid gap-4 sm:grid-cols-3">
            {Object.entries(links).map(([key, value]) => (
              <label key={key} className="block space-y-1 text-sm">
                <span className="font-medium capitalize text-slate-700">{key} URL</span>
                <input
                  type="url"
                  value={value}
                  onChange={(event) => setLinks((current) => ({ ...current, [key]: event.target.value }))}
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200"
                />
              </label>
            ))}
          </div>
        </Card>

        {PROFILE_SECTIONS.map((section) => (
          <Card key={section}>
            <div className="mb-4 flex items-center justify-between gap-3">
              <h2 className="font-semibold text-slate-900">{titleCase(section)}</h2>
              <button
                type="button"
                onClick={() => addSectionItem(section)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                <Plus className="h-4 w-4" /> Add
              </button>
            </div>
            {sections[section].length === 0 ? (
              <p className="text-sm text-slate-500">No {section} added yet.</p>
            ) : (
              <div className="space-y-3">
                {sections[section].map((item, index) => (
                  <div className="grid gap-3 rounded-lg border border-slate-200 p-3 sm:grid-cols-3" key={item.id}>
                    <input
                      aria-label={`${section} title ${index + 1}`}
                      placeholder="Title or qualification"
                      value={item.data.title ?? ""}
                      onChange={(event) => editSectionItem(section, index, "title", event.target.value)}
                      className="rounded-md border border-slate-300 px-3 py-2 text-sm"
                    />
                    <input
                      aria-label={`${section} organization ${index + 1}`}
                      placeholder="Organization or institution"
                      value={item.data.organization ?? item.data.institution ?? ""}
                      onChange={(event) => {
                        editSectionItem(section, index, "organization", event.target.value);
                        if (section === "education") editSectionItem(section, index, "institution", event.target.value);
                      }}
                      className="rounded-md border border-slate-300 px-3 py-2 text-sm"
                    />
                    <div className="flex gap-2">
                      <input
                        aria-label={`${section} details ${index + 1}`}
                        placeholder="Dates or details"
                        value={item.data.details ?? item.data.date_range ?? ""}
                        onChange={(event) => editSectionItem(section, index, "details", event.target.value)}
                        className="min-w-0 flex-1 rounded-md border border-slate-300 px-3 py-2 text-sm"
                      />
                      {item.source_type !== "MANUAL" && <StatusBadge label={item.verification_status.toLowerCase()} tone="neutral" />}
                      <button
                        type="button"
                        aria-label={`Remove ${section} item ${index + 1}`}
                        onClick={() => setSections((current) => ({ ...current, [section]: current[section].filter((_, itemIndex) => itemIndex !== index) }))}
                        className="rounded-md p-2 text-slate-500 hover:bg-rose-50 hover:text-rose-700"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Card>
        ))}

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={savingProfile}
            className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-slate-700 disabled:opacity-60"
          >
            <Save className="h-4 w-4" /> {savingProfile ? "Saving…" : "Save profile"}
          </button>
        </div>
      </form>

      <Card>
        <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="font-semibold text-slate-900">Skills</h2>
            <p className="mt-1 text-sm text-slate-500">Skills are normalized and saved to the canonical skill catalog.</p>
          </div>
          <button
            type="button"
            onClick={() => setSkills((current) => [...current, {
              id: `draft-${Date.now()}`, name: "", normalized_name: "", proficiency_level: "intermediate",
              years_experience: null, is_primary: false, source_resume_id: null,
              source_type: "MANUAL", verification_status: "VERIFIED",
            }])}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            <Plus className="h-4 w-4" /> Add skill
          </button>
        </div>
        <div className="space-y-3">
          {skills.map((skill, index) => (
            <div key={skill.id || `${skill.name}-${index}`} className="grid gap-3 sm:grid-cols-[1fr_180px_140px_auto]">
              <input
                aria-label={`Skill ${index + 1}`}
                placeholder="Skill name"
                value={skill.name}
                onChange={(event) => setSkills((current) => current.map((row, rowIndex) => rowIndex === index ? { ...row, name: event.target.value, normalized_name: event.target.value.trim().toLowerCase() } : row))}
                className="rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
              <select
                aria-label={`Skill proficiency ${index + 1}`}
                value={skill.proficiency_level}
                onChange={(event) => setSkills((current) => current.map((row, rowIndex) => rowIndex === index ? { ...row, proficiency_level: event.target.value } : row))}
                className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                {["beginner", "intermediate", "advanced", "expert"].map((level) => <option key={level}>{level}</option>)}
              </select>
              <input
                aria-label={`Skill years ${index + 1}`}
                type="number"
                min="0"
                step="0.5"
                placeholder="Years"
                value={skill.years_experience ?? ""}
                onChange={(event) => setSkills((current) => current.map((row, rowIndex) => rowIndex === index ? { ...row, years_experience: event.target.value ? Number(event.target.value) : null } : row))}
                className="rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
              <button
                type="button"
                aria-label={`Remove skill ${index + 1}`}
                onClick={() => setSkills((current) => current.filter((_, rowIndex) => rowIndex !== index))}
                className="rounded-md p-2 text-slate-500 hover:bg-rose-50 hover:text-rose-700"
              >
                <Trash2 className="h-4 w-4" />
              </button>
            </div>
          ))}
          {skills.length === 0 && <p className="text-sm text-slate-500">No skills recorded yet.</p>}
        </div>
        <div className="mt-4 flex justify-end">
          <button type="button" onClick={() => void saveSkills()} disabled={savingSkills} className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60">
            {savingSkills ? "Saving…" : "Save skills"}
          </button>
        </div>
      </Card>
    </div>
  );
}
