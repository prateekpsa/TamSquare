import { z } from 'zod'

export const CONFIDENTIALITY_OPTIONS = [
  { value: 'internal', label: 'Internal (organisation can view)' },
  { value: 'public', label: 'Public' },
  { value: 'confidential', label: 'Confidential (local model only)' },
] as const

export const questionSchema = z.object({
  question: z
    .string()
    .trim()
    .min(10, 'Must be at least 10 characters.')
    .max(2000, 'Must be at most 2000 characters.'),
  confidentiality: z.enum(['public', 'internal', 'confidential']),
})
export type QuestionValues = z.infer<typeof questionSchema>
