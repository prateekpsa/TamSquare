import type { UserRole } from '../api/users'

export interface RoleInfo {
  value: UserRole
  label: string
  /** One line for a legend: what this role adds over the one below it. */
  summary: string
  /** Full sentence for the places where someone is choosing a role (new user, role change). */
  description: string
}

/** Role names and what each can do, from the permission table in docs/api_contracts.md section 3. */
export const ROLES: readonly RoleInfo[] = [
  {
    value: 'viewer',
    label: 'Viewer',
    summary: 'Reads estimates and exports them.',
    description: 'Reads estimates shared with the organisation and creates exports. Cannot create or change estimates.',
  },
  {
    value: 'analyst',
    label: 'Analyst',
    summary: 'Also creates and edits estimates, adds published figures and downloads snapshots.',
    description: 'Everything a viewer can do, plus create estimates, edit assumptions, add published figures and download raw snapshots.',
  },
  {
    value: 'admin',
    label: 'Admin',
    summary: 'Also manages users and sources, reads the audit log and sees confidential estimates.',
    description: 'Everything an analyst can do, plus manage users and sources, read the audit log and see confidential estimates.',
  },
]

/** Display name for a role id; unknown ids are shown as sent. */
export const roleLabel = (role: string) => ROLES.find((r) => r.value === role)?.label ?? role
