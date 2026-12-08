import { createClient } from '@supabase/supabase-js'
import type { Database } from '../types/database'

const supabaseUrl = (import.meta.env.VITE_SUPABASE_URL as string) || 'http://localhost:54321'
const supabaseAnonKey = (import.meta.env.VITE_SUPABASE_ANON_KEY as string) || 'local-anon-key'

export const supabase = createClient<Database>(supabaseUrl, supabaseAnonKey)
