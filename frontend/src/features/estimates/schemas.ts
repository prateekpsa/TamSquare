import { z } from 'zod'

export const QUESTION_MAX_LENGTH = 2000
export const QUESTION_MIN_LENGTH = 10

export const CONFIDENTIALITY_OPTIONS = [
  {
    value: 'internal',
    label: 'Internal (organisation can view)',
    description: 'Everyone in your organisation can view this estimate.',
  },
  {
    value: 'public',
    label: 'Public',
    description: 'Everyone in your organisation can view this estimate. It may use faster hosted models.',
  },
  {
    value: 'confidential',
    label: 'Confidential (local model only)',
    description: 'Only you and admins can view it, and nothing leaves the local model. Runs take longer.',
  },
] as const

export const questionSchema = z.object({
  question: z
    .string()
    .trim()
    .min(1, 'Enter a question to size.')
    .min(QUESTION_MIN_LENGTH, `Add a little more detail: at least ${QUESTION_MIN_LENGTH} characters.`)
    .max(QUESTION_MAX_LENGTH, `Shorten the question: at most ${QUESTION_MAX_LENGTH} characters.`),
  confidentiality: z.enum(['public', 'internal', 'confidential']),
})
export type QuestionValues = z.infer<typeof questionSchema>
