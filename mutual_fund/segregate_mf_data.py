import pandas as pd
import os
import re
import csv

def segregate_data(input_file, output_dir):
    # Ensure output directory exists
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)

    # Read the input CSV
    print(f"Reading {input_file}...")
    # Use the same quoting settings as the conversion script for consistency
    df = pd.read_csv(input_file, encoding='latin-1', quoting=csv.QUOTE_NONE)
    total_input_rows = len(df)
    
    # Identify duplicate ISINs across the entire dataset for flagging
    print("Identifying duplicate ISINs...")
    isin_counts = df['ISIN'].value_counts()
    duplicate_isins = set(isin_counts[isin_counts > 1].index.tolist())

    # Define keywords/patterns
    plan_patterns = {
        "Regular": r"Regular\s+Plan|Regular(?!\s+Plan)",
        "Direct": r"Direct\s+Plan|Direct(?!\s+Plan)"
    }
    
    option_patterns = {
        "Growth": r"Growth",
        "Div_Pay": r"Dividend\s+Payout|IDCW\s+Payout|Payout|monthly\s+payment",
        "Reinvest": r"Reinvestment|Dividend\s+Reinvestment|IDCW\s+Reinvestment"
    }

    # Helper function to find matching plan/option
    def get_matches(text, patterns):
        found = []
        for key, pattern in patterns.items():
            if re.search(pattern, str(text), re.IGNORECASE):
                found.append(key)
        return found

    # Map internal keys to user requested file keys
    key_mapping = {
        "Regular_Growth": "Regular_Growth",
        "Regular_Div_Pay": "Regular_Div_Pay_IDCW",
        "Regular_Reinvest": "Regular_Reinvest_IDCW",
        "Direct_Growth": "Direct_Growth",
        "Direct_Div_Pay": "Direct_Div_Pay_IDCW",
        "Direct_Reinvest": "Direct_Reinvest_IDCW"
    }

    # Data structures for results
    category_rows = {k: [] for k in key_mapping.keys()}
    inseparable_rows = []

    print("Categorizing rows based on keywords (Old Workflow)...")
    
    for idx, row in df.iterrows():
        scheme_name = str(row['Scheme Name'])
        found_plans = get_matches(scheme_name, plan_patterns)
        found_options = get_matches(scheme_name, option_patterns)
        
        comment = ""
        category = None
        
        # Check for ISIN duplication for flag
        if row['ISIN'] in duplicate_isins:
            comment = "Same isin code or same item with same isin"

        # Determination of Category
        if not found_plans and not found_options:
            category = None
            comment = "No keyword matches for Plan or Option" if not comment else comment + " | No keyword matches"
        elif len(found_plans) > 1:
            category = None
            comment = f"Multiple Plan keywords found: {found_plans}" if not comment else comment + f" | Multiple Plans: {found_plans}"
        elif not found_plans:
            category = None
            comment = "No Plan keyword found (Regular/Direct)" if not comment else comment + " | No Plan found"
        elif len(found_options) > 1:
            # Check if one of them is Reinvest, which takes priority
            if "Reinvest" in found_options:
                plan = found_plans[0] if found_plans else None
                if plan:
                    category = f"{plan}_Reinvest"
                else:
                    comment = "Multiple Options (incl. Reinvest) but no Plan found" if not comment else comment + " | Multiple Options found"
            else:
                category = None
                comment = f"Multiple Option keywords found: {found_options}" if not comment else comment + f" | Multiple Options: {found_options}"
        elif not found_options:
            category = None
            comment = "No Option keyword found (Growth/Payout/Reinvest)" if not comment else comment + " | No Option found"
        else:
            # Exactly one plan and one option
            plan = found_plans[0]
            option = found_options[0]
            category = f"{plan}_{option}"

        # Assign to appropriate list
        row_dict = row.to_dict()
        row_dict['Comment'] = comment
        
        if category:
            category_rows[category].append(row_dict)
        else:
            inseparable_rows.append(row_dict)

    # --- Post-Segregation Deduplication ---
    total_removed_duplicates = 0

    def process_file_data(data_list, is_inseparable=False):
        nonlocal total_removed_duplicates
        if not data_list:
            return pd.DataFrame()
        
        temp_df = pd.DataFrame(data_list)
        
        # If inseparable, remove identifier columns first as requested previously
        if is_inseparable:
            temp_df = temp_df.drop(columns=['Scheme Code', 'Unique No'], errors='ignore')
        
        # Deduplicate based on ISIN regardless of other values
        before_count = len(temp_df)
        temp_df = temp_df.drop_duplicates(subset=['ISIN'], keep='first')
        after_count = len(temp_df)
        
        total_removed_duplicates += (before_count - after_count)
        return temp_df

    # Function to save CSV with Comment column first
    def save_final_csv(out_df, filename, base_cols, is_inseparable=False):
        filepath = os.path.join(output_dir, filename)
        
        if out_df.empty:
            # Create empty shell with correct headers
            expected_cols = [c for c in base_cols if c not in (['Scheme Code', 'Unique No'] if is_inseparable else [])]
            out_df = pd.DataFrame(columns=['Comment'] + expected_cols)
        else:
            # Ensure 'Comment' is first
            cols = ['Comment'] + [c for c in out_df.columns if c != 'Comment']
            out_df = out_df[cols]
            
            # Re-ensure all expected meta-headers exist
            expected_cols = [c for c in base_cols if c not in (['Scheme Code', 'Unique No'] if is_inseparable else [])]
            for col in expected_cols:
                if col not in out_df.columns:
                    out_df[col] = None
            out_df = out_df[['Comment'] + expected_cols]

        out_df.to_csv(filepath, index=False)

    print("Performing post-segregation deduplication by ISIN...")
    rows_segregated_count = 0
    
    # Save category files
    for internal_key, data_list in category_rows.items():
        user_filename = f"{key_mapping[internal_key]}.csv"
        df_cleaned = process_file_data(data_list, is_inseparable=False)
        save_final_csv(df_cleaned, user_filename, df.columns, is_inseparable=False)
        rows_segregated_count += len(df_cleaned)

    # Save inseparable file
    inseparable_df_cleaned = process_file_data(inseparable_rows, is_inseparable=True)
    save_final_csv(inseparable_df_cleaned, "inseperable.csv", df.columns, is_inseparable=True)

    # Summary Report
    summary_msg = [
        f"1.Total Rows: {total_input_rows}",
        f"2.No. of rows seggregated: {rows_segregated_count}",
        f"3.No. of rows not seggregat or moved to inseperable.csv: {len(inseparable_df_cleaned)}",
        f"4.Total Removed Duplicates (ISIN-based deduplication after segregation): {total_removed_duplicates}"
    ]
    summary_path = os.path.join(output_dir, "segregation_summary.txt")
    with open(summary_path, 'w') as f:
        f.write("\n".join(summary_msg))

    print("\n".join(summary_msg))
    print(f"All files saved to {output_dir}")

if __name__ == "__main__":
    base_path = r"C:\Users\anike\Desktop\Ocean_dev\mutual_fund"
    input_file = os.path.join(base_path, "SCHMSTRPHY_17112025.csv")
    segregate_data(input_file, base_path)
