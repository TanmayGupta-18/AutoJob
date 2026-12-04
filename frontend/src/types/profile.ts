export type SourceType = "RESUME" | "MANUAL" | "USER_CONFIRMED";
export type VerificationStatus = "UNVERIFIED" | "VERIFIED" | "REJECTED";
export type ProfileSection =
  | "profile"
  | "education"
  | "experience"
  | "skills"
  | "projects"
  | "certifications"
  | "achievements";
export type ItemSection = Exclude<ProfileSection, "profile" | "skills">;

export interface Provenance {
  source_type: SourceType;
  verification_status: VerificationStatus;
}

export interface ProfileSkill extends Provenance {
  id: string;
  name: string;
  normalized_name: string;
  proficiency_level: string;
  years_experience: number | null;
  is_primary: boolean;
  source_resume_id: string | null;
}

export interface ProfileItem extends Provenance {
  id: string;
  section_type: ItemSection;
  data: Record<string, string | null>;
  source_resume_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface MasterProfile {
  id: string;
  full_name: string | null;
  email: string | null;
  phone: string | null;
  headline: string | null;
  summary: string | null;
  location_city: string | null;
  location_state: string | null;
  country: string;
  preferred_locations: string[];
  work_authorization: string | null;
  notice_period_days: number | null;
  years_of_experience: number | null;
  current_ctc_inr: number | null;
  expected_ctc_inr: number | null;
  links: Record<string, string>;
  preferences: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  field_provenance: Record<string, Provenance>;
  skills: ProfileSkill[];
  sections: Record<ItemSection, ProfileItem[]>;
}

export interface ResumeExtraction {
  id: string;
  status: "PENDING" | "CONFIRMED" | "REJECTED" | "FAILED";
  source_type: SourceType;
  verification_status: VerificationStatus;
  original_text: string;
  structured_data: {
    profile: Record<string, string>;
    sections: Record<string, unknown[]>;
  };
  conflicts: ResumeConflict[];
  reviewed_sections: string[];
  resolutions: Record<string, unknown>;
  parser_version: string;
  error_message: string | null;
  created_at: string;
  reviewed_at: string | null;
}

export interface ResumeConflict {
  key: string;
  section: string;
  field: string;
  existing: unknown;
  incoming: unknown;
  extraction_id?: string;
  resume_id?: string;
  filename?: string | null;
}

export interface ResumeRecord {
  id: string;
  title: string;
  original_filename: string | null;
  mime_type: string | null;
  size_bytes: number | null;
  sha256: string | null;
  upload_status: string;
  target_role: string | null;
  created_at: string;
  updated_at: string;
  extraction?: ResumeExtraction | null;
}

export interface ResumeUploadResult {
  resume: ResumeRecord & { extraction: ResumeExtraction | null };
}

export interface UploadProgress {
  loaded: number;
  total?: number;
}
