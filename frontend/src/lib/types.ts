export type ProductStatus = "pending" | "queued" | "processing" | "completed" | "partial" | "failed";
export type Category = "main_gallery" | "product_details" | "lifestyle" | "infographics" | "description" | "aplus" | "video";

export const CATEGORY_LABELS: Record<Category, string> = {
  main_gallery: "Main Gallery",
  product_details: "Product Details",
  lifestyle: "Lifestyle",
  infographics: "Infographics",
  description: "Description",
  aplus: "A+ Content",
  video: "Video",
};
export const CATEGORY_ORDER: Category[] = ["main_gallery", "product_details", "lifestyle", "infographics", "description", "aplus"];
const FOLDERS: Record<Category, string> = {
  main_gallery: "Images/Product_Gallery",
  product_details: "Images/Product_Gallery",
  lifestyle: "Images/Product_Gallery",
  infographics: "Images/Product_Gallery",
  description: "Images/A+_Content/Product_Description_Images",
  aplus: "Images/A+_Content",
  video: "Videos",
};
export const categoryFolder = (c: Category) => FOLDERS[c];

export interface Asset {
  id: string;
  product_id: string;
  kind: "image" | "video";
  section: "gallery" | "description" | "aplus" | "brand_story" | "video";
  category: Category;
  auto_category: Category | null;
  source_url: string;
  original_url: string;
  content_type: string | null;
  file_ext: string | null;
  width: number | null;
  height: number | null;
  bytes: number | null;
  duplicate_of_id: string | null;
  position: number;
  selected: boolean;
  custom_name: string | null;
  status: "downloaded" | "url_only" | "failed";
  error: string | null;
  meta: { variant?: string; alt?: string; title?: string; duration_seconds?: number; thumbnail_url?: string; found_in?: string };
  has_file: boolean;
  has_thumb: boolean;
}

export interface ProductSummary {
  id: string;
  asin: string;
  marketplace: string;
  domain: string;
  url: string;
  title: string | null;
  brand: string | null;
  currency: string | null;
  price_current: number | null;
  price_original: number | null;
  price_text: string | null;
  price_original_text: string | null;
  status: ProductStatus;
  error_code: string | null;
  error_message: string | null;
  primary_asset_id: string | null;
  attempts: number;
  created_at: string;
  extracted_at: string | null;
  image_count: number;
  gallery_count: number;
  aplus_count: number;
  description_image_count: number;
  video_count: number;
}

export interface ProductDetail extends ProductSummary {
  description: string | null;
  bullets: string[];
  warnings: string[];
  data_source: string | null;
  assets: Asset[];
}

export interface BatchCounts {
  total: number;
  pending: number;
  processing: number;
  completed: number;
  partial: number;
  failed: number;
}

export interface Batch {
  id: string;
  name: string;
  product_title: string | null;
  source: "single" | "multiple" | "csv";
  status: "queued" | "running" | "completed" | "completed_with_errors" | "cancelled";
  created_at: string;
  finished_at: string | null;
  counts: BatchCounts;
  preview_asset_ids: string[];
}

export interface BatchDetail extends Batch {
  items: { id: string; input_url: string; position: number; reused: boolean; product: ProductSummary }[];
}

export interface ReviewRow {
  row: number;
  input: string;
  valid: boolean;
  error_code?: string;
  error?: string;
  asin?: string;
  marketplace?: string;
  marketplace_name?: string;
  domain?: string;
  canonical_url?: string;
  duplicate_of_row?: number;
  existing_product_id?: string;
  existing_status?: ProductStatus;
}

export type ExportPreset =
  | "product_images"
  | "product_videos"
  | "selected_products_images"
  | "aplus_images"
  | "descriptions"
  | "full_catalog"
  | "custom";

export interface ExportRequest {
  preset: ExportPreset;
  product_ids?: string[];
  asset_ids?: string[];
  categories?: string[];
  images?: boolean;
  aplus?: boolean;
  videos?: boolean;
  info?: boolean;
  master?: boolean;
  selected_only?: boolean;
  include_duplicates?: boolean;
  root_folder?: string;
  product_folder_template?: string;
  filename_template?: string;
  label?: string;
}

export interface ExportJob {
  id: string;
  preset: ExportPreset;
  options: ExportRequest;
  status: "queued" | "running" | "ready" | "failed";
  progress: number;
  filename: string | null;
  bytes: number | null;
  file_count: number | null;
  error: string | null;
  created_at: string;
  finished_at: string | null;
}

export interface Stats {
  total_products: number;
  completed: number;
  failed: number;
  in_progress: number;
  total_images: number;
  aplus_images: number;
  total_videos: number;
  total_batches: number;
}
