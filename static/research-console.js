"use strict";
    const API="/api/v1";
    const SAFE_ID=/^CFP_[0-9a-f]{32}$/;
    const ANTIGENS=["CD19","CD20","BCMA","HER2","EGFR","PD-L1","MUC1","CEA"];
    let authToken=null;
    let currentUser=null;
    const out=document.getElementById("out");

    function show(value){
      if(out) out.textContent=typeof value==="string"?value:JSON.stringify(value,null,2);
    }
    function validId(value){return SAFE_ID.test(value)}
    function createPseudonymousPatientId(){
      if(!window.crypto||typeof window.crypto.getRandomValues!=="function"){
        throw new Error("مرورگر مولد تصادفی امن را پشتیبانی نمی‌کند؛ ثبت بیمار متوقف شد.");
      }
      const bytes=new Uint8Array(16);
      window.crypto.getRandomValues(bytes);
      return "CFP_"+Array.from(bytes,value=>value.toString(16).padStart(2,"0")).join("");
    }
    function setVisible(id,visible){document.getElementById(id).hidden=!visible}
    function clearSession(){
      authToken=null;
      currentUser=null;
      document.getElementById("loginPassword").value="";
      document.getElementById("patientId").value="";
      document.getElementById("planPatient").value="";
      document.getElementById("authMessage").textContent="";
      document.getElementById("sessionSummary").textContent="ورود انجام نشده است.";
      document.getElementById("sessionName").textContent="—";
      document.getElementById("sessionRole").textContent="—";
      document.getElementById("accessNotice").textContent="";
      ["sessionPanel","environmentPanel","profilePanel","planPanel","outputPanel"].forEach(id=>setVisible(id,false));
      setVisible("loginPanel",true);
      show("برای استفاده از کنسول پژوهشی وارد حساب مجاز شوید.");
    }

    async function requestJson(path,options={}){
      const {publicRequest=false,...fetchOptions}=options;
      const headers={"Content-Type":"application/json","Accept":"application/json",...(fetchOptions.headers||{})};
      if(authToken&&!publicRequest) headers.Authorization="Bearer "+authToken;
      const response=await fetch(API+path,{
        ...fetchOptions,
        headers,
        cache:"no-store",
        credentials:"same-origin"
      });
      const raw=await response.text();
      let payload;
      try{payload=raw?JSON.parse(raw):null}catch{payload={detail:"پاسخ سرور JSON معتبر نبود."}}
      if(response.status===401&&authToken&&!publicRequest) clearSession();
      if(!response.ok){
        const detail=typeof payload?.detail==="string"?payload.detail:"درخواست انجام نشد.";
        throw new Error("HTTP "+response.status+" — "+detail);
      }
      return payload;
    }

    async function withBusy(button,operation){
      button.disabled=true;
      const previous=button.textContent;
      button.textContent="در حال اجرا…";
      try{await operation()}catch(error){
        const message="خطا: "+(error instanceof Error?error.message:"خطای نامشخص");
        if(!document.getElementById("loginPanel").hidden){
          document.getElementById("authMessage").textContent=message;
        }else{show(message)}
      }
      finally{button.disabled=false;button.textContent=previous}
    }

    async function loadGovernance(){
      try{
        const data=await requestJson("/ml/governance",{method:"GET",publicRequest:true});
        document.getElementById("governanceNotice").textContent=data.notice||"فقط پژوهشی: اعتبار بالینی اثبات نشده است.";
      }catch{
        document.getElementById("governanceNotice").textContent="فقط پژوهشی: وضعیت حاکمیت مدل از سرور دریافت نشد؛ خروجی برای تصمیم درمانی استفاده نشود.";
      }
    }

    async function loadEnvironmentSummary(){
      const apiStatus=document.getElementById("apiStatus");
      const registryStatus=document.getElementById("registryStatus");
      try{
        const health=await requestJson("/health/ready",{method:"GET",publicRequest:true});
        apiStatus.textContent="API: "+(health.status||"نامشخص")+" | پایگاه داده: "+(health.services?.database||"نامشخص")+" | مدل: "+(health.services?.response_model||"نامشخص");
      }catch(error){apiStatus.textContent="وضعیت API در دسترس نیست: "+error.message}
      try{
        const registry=await requestJson("/ml/registry",{method:"GET"});
        registryStatus.textContent="نسخه تولیدی: "+(registry.production_version||"هیچ نسخه‌ای ثبت نشده است")+" | نسخه‌های پژوهشی: "+(registry.versions||[]).map(v=>v.version||v.name||"نسخه").join(", ");
      }catch(error){registryStatus.textContent="وضعیت ثبت مدل دریافت نشد: "+error.message}
    }

    async function establishSession(token){
      authToken=token;
      try{
        currentUser=await requestJson("/auth/me",{method:"GET"});
      }catch(error){
        clearSession();
        throw error;
      }
      setVisible("loginPanel",false);
      setVisible("sessionPanel",true);
      document.getElementById("sessionName").textContent=currentUser.full_name||currentUser.email;
      document.getElementById("sessionRole").textContent="نقش: "+currentUser.role+" | شناسه حساب: "+currentUser.user_id;
      document.getElementById("sessionSummary").textContent=(currentUser.full_name||currentUser.email)+" · "+currentUser.role;
      const hasResearchAccess=["scientist","admin"].includes(currentUser.role);
      document.getElementById("accessNotice").textContent=hasResearchAccess
        ?"دسترسی پژوهشی فعال است. فقط از شناسه‌ها و مقادیر ساختگی یا مجاز استفاده کنید."
        :"این حساب مجوز گردش کار پژوهشی را ندارد. برای دسترسی، نقش scientist یا admin لازم است.";
      ["environmentPanel","profilePanel","planPanel","outputPanel"].forEach(id=>setVisible(id,hasResearchAccess));
      if(hasResearchAccess) await loadEnvironmentSummary();
    }

    document.getElementById("loginForm").addEventListener("submit",event=>{
      event.preventDefault();
      const button=document.getElementById("loginButton");
      const email=document.getElementById("loginEmail").value.trim();
      const password=document.getElementById("loginPassword").value;
      withBusy(button,async()=>{
        const result=await requestJson("/auth/login",{method:"POST",publicRequest:true,body:JSON.stringify({email,password})});
        await establishSession(result.access_token);
        document.getElementById("loginPassword").value="";
        document.getElementById("authMessage").textContent="";
        show("ورود موفق بود. ابتدا وضعیت محیط را بررسی و سپس سناریوی پژوهشی را اجرا کنید.");
      });
    });

    document.getElementById("logoutButton").addEventListener("click",()=>{
      const button=document.getElementById("logoutButton");
      withBusy(button,async()=>{
        let message;
        try{
          await requestJson("/auth/logout",{method:"POST"});
          message="خروج امن انجام شد؛ توکن‌های قبلی این حساب در سرور باطل شدند.";
        }catch(error){
          message="توکن از این صفحه پاک شد، اما ابطال سمت سرور تأیید نشد: "+(error instanceof Error?error.message:"خطای نامشخص");
        }finally{
          clearSession();
        }
        document.getElementById("authMessage").textContent=message;
      });
    });

    document.getElementById("refreshStatusButton").addEventListener("click",()=>{
      withBusy(document.getElementById("refreshStatusButton"),loadEnvironmentSummary);
    });

    document.getElementById("generatePatientIdButton").addEventListener("click",()=>{
      try{
        const patientId=createPseudonymousPatientId();
        document.getElementById("patientId").value=patientId;
        document.getElementById("planPatient").value=patientId;
        show("شناسه مستعار تصادفی تولید شد. این شناسه به‌تنهایی هیچ مشخصه هویتی را در بر ندارد.");
      }catch(error){
        show(error instanceof Error?error.message:"تولید شناسه امن ممکن نشد.");
      }
    });

    document.getElementById("registerForm").addEventListener("submit",event=>{
      event.preventDefault();
      const button=document.getElementById("registerButton");
      const patient_id=document.getElementById("patientId").value.trim();
      if(!validId(patient_id)){show("شناسه نامعتبر است؛ ابتدا یک شناسه مستعار CFP_ با دکمه تولید شناسه امن بسازید.");return}

      let antigen_expression;
      let hlaValues;
      try{
        antigen_expression=ANTIGENS.map(antigen=>{
          const field=document.querySelector('[data-antigen="'+antigen+'"]');
          const value=Number(field.value);
          if(field.value.trim()===""||!Number.isFinite(value)||value<0||value>100) throw new Error("برای هر هشت آنتی‌ژن باید مقدار اندازه‌گیری‌شده بین صفر تا صد وارد شود.");
          return {antigen,expression_pct:value};
        });
        const hlaA=document.getElementById("hla_a");
        const hlaDrb=document.getElementById("hla_drb");
        hlaValues=[hlaA,hlaDrb].map(field=>{
          const value=Number(field.value);
          if(field.value.trim()===""||!Number.isInteger(value)||value<0||value>2) throw new Error("هر دو مقدار HLA باید عدد صحیح بین صفر و دو باشند.");
          return value;
        });
      }catch(error){show(error instanceof Error?error.message:"ورودی پروفایل نامعتبر است.");return}
      const payload={
        patient_id,
        hla_profile:[
          {allele:"HLA-A*02:01",copies:hlaValues[0]},
          {allele:"HLA-DRB1*01:01",copies:hlaValues[1]}
        ],
        antigen_expression
      };
      withBusy(button,async()=>{
        const result=await requestJson("/patients/",{method:"POST",body:JSON.stringify(payload)});
        show(result);
        document.getElementById("planPatient").value=patient_id;
      });
    });

    document.getElementById("planForm").addEventListener("submit",event=>{
      event.preventDefault();
      const button=document.getElementById("planButton");
      const patient_id=document.getElementById("planPatient").value.trim();
      const target_antigen=document.getElementById("targetAntigen").value;
      const car_version=document.getElementById("carVersion").value;
      const dose_cells=Number(document.getElementById("doseCells").value);
      if(!validId(patient_id)){show("شناسه نامعتبر است؛ ابتدا یک شناسه مستعار CFP_ با دکمه تولید شناسه امن بسازید.");return}
      if(!Number.isInteger(dose_cells)||dose_cells<=0||dose_cells>1e12){show("پارامتر شبیه‌سازی باید عددی مثبت و در محدوده مجاز باشد.");return}
      withBusy(button,async()=>{
        const data=await requestJson("/therapy/plan",{method:"POST",body:JSON.stringify({patient_id,target_antigen,car_version,dose_cells})});
        show(data);
      });
    });

    clearSession();
    loadGovernance();
