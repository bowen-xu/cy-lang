; ModuleID = '/var/folders/2j/sb9lktsj6x9cwdqxzdtd4kl80000gn/T/tmp_hlwh_0c.cpp'
source_filename = "/var/folders/2j/sb9lktsj6x9cwdqxzdtd4kl80000gn/T/tmp_hlwh_0c.cpp"
target datalayout = "e-m:o-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx26.0.0"

@.str = private unnamed_addr constant [3 x i8] c"%g\00", align 1
@.str.1 = private unnamed_addr constant [5 x i8] c"True\00", align 1
@.str.2 = private unnamed_addr constant [6 x i8] c"False\00", align 1
@_ZTVN10__cxxabiv117__class_type_infoE = external global [0 x ptr]
@_ZTS20cy_runtime_exception = linkonce_odr hidden constant [23 x i8] c"20cy_runtime_exception\00", align 1
@_ZTI20cy_runtime_exception = linkonce_odr hidden constant { ptr, ptr } { ptr getelementptr inbounds (ptr, ptr @_ZTVN10__cxxabiv117__class_type_infoE, i64 2), ptr inttoptr (i64 add (i64 ptrtoint (ptr @_ZTS20cy_runtime_exception to i64), i64 -9223372036854775808) to ptr) }, align 8
@__cy_typeinfo_BaseException = local_unnamed_addr global i8 0, align 1
@__cy_typeinfo_Exception = local_unnamed_addr global i8 0, align 1
@__cy_typeinfo_ValueError = local_unnamed_addr global i8 0, align 1
@__cy_typeinfo_StopIteration = local_unnamed_addr global i8 0, align 1

; Function Attrs: mustprogress uwtable(sync)
define void @_print([2 x i64] %0) local_unnamed_addr #0 {
  %2 = extractvalue [2 x i64] %0, 0
  %3 = inttoptr i64 %2 to ptr
  %4 = extractvalue [2 x i64] %0, 1
  %5 = tail call i64 @"\01_write"(i32 noundef 1, ptr noundef %3, i64 noundef %4)
  ret void
}

declare i64 @"\01_write"(i32 noundef, ptr noundef, i64 noundef) local_unnamed_addr #1

; Function Attrs: mustprogress nounwind uwtable(sync)
define double @_time() local_unnamed_addr #2 {
  %1 = tail call i64 @_ZNSt3__16chrono12system_clock3nowEv() #26
  %2 = sitofp i64 %1 to double
  %3 = fdiv double %2, 1.000000e+06
  ret double %3
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.start.p0(i64 immarg, ptr nocapture) #3

; Function Attrs: nounwind
declare i64 @_ZNSt3__16chrono12system_clock3nowEv() local_unnamed_addr #4

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.end.p0(i64 immarg, ptr nocapture) #3

; Function Attrs: mustprogress nofree nounwind memory(readwrite, argmem: none) uwtable(sync)
define [2 x i64] @_int8_to_str(i8 noundef signext %0) local_unnamed_addr #5 {
  %2 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #27
  %3 = icmp sgt i8 %0, -1
  %4 = tail call i8 @llvm.abs.i8(i8 %0, i1 false)
  %5 = zext i8 %4 to i64
  %6 = getelementptr inbounds i8, ptr %2, i64 31
  store i8 0, ptr %6, align 1, !tbaa !6
  %7 = icmp eq i8 %0, 0
  br i1 %7, label %8, label %10

8:                                                ; preds = %1
  %9 = getelementptr inbounds i8, ptr %2, i64 30
  store i8 48, ptr %9, align 1, !tbaa !6
  br label %10

10:                                               ; preds = %8, %1
  %11 = phi i32 [ 29, %8 ], [ 30, %1 ]
  br i1 %7, label %30, label %12

12:                                               ; preds = %10
  %13 = zext nneg i32 %11 to i64
  br label %14

14:                                               ; preds = %14, %12
  %15 = phi i64 [ %13, %12 ], [ %23, %14 ]
  %16 = phi i64 [ %5, %12 ], [ %18, %14 ]
  %17 = freeze i64 %16
  %18 = udiv i64 %17, 10
  %19 = mul i64 %18, 10
  %20 = sub i64 %17, %19
  %21 = trunc nuw nsw i64 %20 to i8
  %22 = or disjoint i8 %21, 48
  %23 = add nsw i64 %15, -1
  %24 = getelementptr inbounds i8, ptr %2, i64 %15
  store i8 %22, ptr %24, align 1, !tbaa !6
  %25 = icmp ugt i64 %16, 9
  %26 = icmp sgt i64 %15, 0
  %27 = and i1 %26, %25
  br i1 %27, label %14, label %28, !llvm.loop !9

28:                                               ; preds = %14
  %29 = trunc nsw i64 %23 to i32
  br label %30

30:                                               ; preds = %28, %10
  %31 = phi i32 [ %11, %10 ], [ %29, %28 ]
  br i1 %3, label %36, label %32

32:                                               ; preds = %30
  %33 = add nsw i32 %31, -1
  %34 = sext i32 %31 to i64
  %35 = getelementptr inbounds i8, ptr %2, i64 %34
  store i8 45, ptr %35, align 1, !tbaa !6
  br label %36

36:                                               ; preds = %30, %32
  %37 = phi i32 [ %33, %32 ], [ %31, %30 ]
  %38 = sub nsw i32 30, %37
  %39 = sext i32 %38 to i64
  %40 = sext i32 %37 to i64
  %41 = getelementptr inbounds i8, ptr %2, i64 %40
  %42 = getelementptr inbounds i8, ptr %41, i64 1
  tail call void @llvm.memmove.p0.p0.i64(ptr align 1 %2, ptr nonnull align 1 %42, i64 %39, i1 false)
  %43 = ptrtoint ptr %2 to i64
  %44 = insertvalue [2 x i64] poison, i64 %43, 0
  %45 = insertvalue [2 x i64] %44, i64 %39, 1
  ret [2 x i64] %45
}

; Function Attrs: mustprogress nofree nounwind memory(readwrite, argmem: none) uwtable(sync)
define [2 x i64] @_int16_to_str(i16 noundef signext %0) local_unnamed_addr #5 {
  %2 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #27
  %3 = icmp sgt i16 %0, -1
  %4 = tail call i16 @llvm.abs.i16(i16 %0, i1 false)
  %5 = zext i16 %4 to i64
  %6 = getelementptr inbounds i8, ptr %2, i64 31
  store i8 0, ptr %6, align 1, !tbaa !6
  %7 = icmp eq i16 %0, 0
  br i1 %7, label %8, label %10

8:                                                ; preds = %1
  %9 = getelementptr inbounds i8, ptr %2, i64 30
  store i8 48, ptr %9, align 1, !tbaa !6
  br label %10

10:                                               ; preds = %8, %1
  %11 = phi i32 [ 29, %8 ], [ 30, %1 ]
  br i1 %7, label %30, label %12

12:                                               ; preds = %10
  %13 = zext nneg i32 %11 to i64
  br label %14

14:                                               ; preds = %14, %12
  %15 = phi i64 [ %13, %12 ], [ %23, %14 ]
  %16 = phi i64 [ %5, %12 ], [ %18, %14 ]
  %17 = freeze i64 %16
  %18 = udiv i64 %17, 10
  %19 = mul i64 %18, 10
  %20 = sub i64 %17, %19
  %21 = trunc nuw nsw i64 %20 to i8
  %22 = or disjoint i8 %21, 48
  %23 = add nsw i64 %15, -1
  %24 = getelementptr inbounds i8, ptr %2, i64 %15
  store i8 %22, ptr %24, align 1, !tbaa !6
  %25 = icmp ugt i64 %16, 9
  %26 = icmp sgt i64 %15, 0
  %27 = and i1 %26, %25
  br i1 %27, label %14, label %28, !llvm.loop !9

28:                                               ; preds = %14
  %29 = trunc nsw i64 %23 to i32
  br label %30

30:                                               ; preds = %28, %10
  %31 = phi i32 [ %11, %10 ], [ %29, %28 ]
  br i1 %3, label %36, label %32

32:                                               ; preds = %30
  %33 = add nsw i32 %31, -1
  %34 = sext i32 %31 to i64
  %35 = getelementptr inbounds i8, ptr %2, i64 %34
  store i8 45, ptr %35, align 1, !tbaa !6
  br label %36

36:                                               ; preds = %30, %32
  %37 = phi i32 [ %33, %32 ], [ %31, %30 ]
  %38 = sub nsw i32 30, %37
  %39 = sext i32 %38 to i64
  %40 = sext i32 %37 to i64
  %41 = getelementptr inbounds i8, ptr %2, i64 %40
  %42 = getelementptr inbounds i8, ptr %41, i64 1
  tail call void @llvm.memmove.p0.p0.i64(ptr align 1 %2, ptr nonnull align 1 %42, i64 %39, i1 false)
  %43 = ptrtoint ptr %2 to i64
  %44 = insertvalue [2 x i64] poison, i64 %43, 0
  %45 = insertvalue [2 x i64] %44, i64 %39, 1
  ret [2 x i64] %45
}

; Function Attrs: mustprogress nofree nounwind memory(readwrite, argmem: none) uwtable(sync)
define [2 x i64] @_int32_to_str(i32 noundef %0) local_unnamed_addr #5 {
  %2 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #27
  %3 = icmp sgt i32 %0, -1
  %4 = tail call i32 @llvm.abs.i32(i32 %0, i1 false)
  %5 = zext i32 %4 to i64
  %6 = getelementptr inbounds i8, ptr %2, i64 31
  store i8 0, ptr %6, align 1, !tbaa !6
  %7 = icmp eq i32 %0, 0
  br i1 %7, label %8, label %10

8:                                                ; preds = %1
  %9 = getelementptr inbounds i8, ptr %2, i64 30
  store i8 48, ptr %9, align 1, !tbaa !6
  br label %10

10:                                               ; preds = %8, %1
  %11 = phi i32 [ 29, %8 ], [ 30, %1 ]
  br i1 %7, label %30, label %12

12:                                               ; preds = %10
  %13 = zext nneg i32 %11 to i64
  br label %14

14:                                               ; preds = %14, %12
  %15 = phi i64 [ %13, %12 ], [ %23, %14 ]
  %16 = phi i64 [ %5, %12 ], [ %18, %14 ]
  %17 = freeze i64 %16
  %18 = udiv i64 %17, 10
  %19 = mul i64 %18, 10
  %20 = sub i64 %17, %19
  %21 = trunc nuw nsw i64 %20 to i8
  %22 = or disjoint i8 %21, 48
  %23 = add nsw i64 %15, -1
  %24 = getelementptr inbounds i8, ptr %2, i64 %15
  store i8 %22, ptr %24, align 1, !tbaa !6
  %25 = icmp ugt i64 %16, 9
  %26 = icmp sgt i64 %15, 0
  %27 = and i1 %26, %25
  br i1 %27, label %14, label %28, !llvm.loop !9

28:                                               ; preds = %14
  %29 = trunc nsw i64 %23 to i32
  br label %30

30:                                               ; preds = %28, %10
  %31 = phi i32 [ %11, %10 ], [ %29, %28 ]
  br i1 %3, label %36, label %32

32:                                               ; preds = %30
  %33 = add nsw i32 %31, -1
  %34 = sext i32 %31 to i64
  %35 = getelementptr inbounds i8, ptr %2, i64 %34
  store i8 45, ptr %35, align 1, !tbaa !6
  br label %36

36:                                               ; preds = %30, %32
  %37 = phi i32 [ %33, %32 ], [ %31, %30 ]
  %38 = sub nsw i32 30, %37
  %39 = sext i32 %38 to i64
  %40 = sext i32 %37 to i64
  %41 = getelementptr inbounds i8, ptr %2, i64 %40
  %42 = getelementptr inbounds i8, ptr %41, i64 1
  tail call void @llvm.memmove.p0.p0.i64(ptr align 1 %2, ptr nonnull align 1 %42, i64 %39, i1 false)
  %43 = ptrtoint ptr %2 to i64
  %44 = insertvalue [2 x i64] poison, i64 %43, 0
  %45 = insertvalue [2 x i64] %44, i64 %39, 1
  ret [2 x i64] %45
}

; Function Attrs: mustprogress nofree nounwind memory(readwrite, argmem: none) uwtable(sync)
define [2 x i64] @_int64_to_str(i64 noundef %0) local_unnamed_addr #5 {
  %2 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #27
  %3 = icmp sgt i64 %0, -1
  %4 = tail call i64 @llvm.abs.i64(i64 %0, i1 true)
  %5 = getelementptr inbounds i8, ptr %2, i64 31
  store i8 0, ptr %5, align 1, !tbaa !6
  %6 = icmp eq i64 %0, 0
  br i1 %6, label %7, label %9

7:                                                ; preds = %1
  %8 = getelementptr inbounds i8, ptr %2, i64 30
  store i8 48, ptr %8, align 1, !tbaa !6
  br label %9

9:                                                ; preds = %7, %1
  %10 = phi i32 [ 29, %7 ], [ 30, %1 ]
  br i1 %6, label %29, label %11

11:                                               ; preds = %9
  %12 = zext nneg i32 %10 to i64
  br label %13

13:                                               ; preds = %13, %11
  %14 = phi i64 [ %12, %11 ], [ %22, %13 ]
  %15 = phi i64 [ %4, %11 ], [ %17, %13 ]
  %16 = freeze i64 %15
  %17 = udiv i64 %16, 10
  %18 = mul i64 %17, 10
  %19 = sub i64 %16, %18
  %20 = trunc nuw nsw i64 %19 to i8
  %21 = or disjoint i8 %20, 48
  %22 = add nsw i64 %14, -1
  %23 = getelementptr inbounds i8, ptr %2, i64 %14
  store i8 %21, ptr %23, align 1, !tbaa !6
  %24 = icmp ugt i64 %15, 9
  %25 = icmp sgt i64 %14, 0
  %26 = and i1 %25, %24
  br i1 %26, label %13, label %27, !llvm.loop !9

27:                                               ; preds = %13
  %28 = trunc nsw i64 %22 to i32
  br label %29

29:                                               ; preds = %27, %9
  %30 = phi i32 [ %10, %9 ], [ %28, %27 ]
  br i1 %3, label %35, label %31

31:                                               ; preds = %29
  %32 = add nsw i32 %30, -1
  %33 = sext i32 %30 to i64
  %34 = getelementptr inbounds i8, ptr %2, i64 %33
  store i8 45, ptr %34, align 1, !tbaa !6
  br label %35

35:                                               ; preds = %29, %31
  %36 = phi i32 [ %32, %31 ], [ %30, %29 ]
  %37 = sub nsw i32 30, %36
  %38 = sext i32 %37 to i64
  %39 = sext i32 %36 to i64
  %40 = getelementptr inbounds i8, ptr %2, i64 %39
  %41 = getelementptr inbounds i8, ptr %40, i64 1
  tail call void @llvm.memmove.p0.p0.i64(ptr align 1 %2, ptr nonnull align 1 %41, i64 %38, i1 false)
  %42 = ptrtoint ptr %2 to i64
  %43 = insertvalue [2 x i64] poison, i64 %42, 0
  %44 = insertvalue [2 x i64] %43, i64 %38, 1
  ret [2 x i64] %44
}

; Function Attrs: mustprogress nofree nounwind memory(readwrite, argmem: none) uwtable(sync)
define [2 x i64] @_uint8_to_str(i8 noundef zeroext %0) local_unnamed_addr #5 {
  %2 = zext i8 %0 to i64
  %3 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #27
  %4 = getelementptr inbounds i8, ptr %3, i64 31
  store i8 0, ptr %4, align 1, !tbaa !6
  %5 = icmp eq i8 %0, 0
  br i1 %5, label %6, label %8

6:                                                ; preds = %1
  %7 = getelementptr inbounds i8, ptr %3, i64 30
  store i8 48, ptr %7, align 1, !tbaa !6
  br label %8

8:                                                ; preds = %6, %1
  %9 = phi i32 [ 29, %6 ], [ 30, %1 ]
  br i1 %5, label %28, label %10

10:                                               ; preds = %8
  %11 = zext nneg i32 %9 to i64
  br label %12

12:                                               ; preds = %12, %10
  %13 = phi i64 [ %11, %10 ], [ %21, %12 ]
  %14 = phi i64 [ %2, %10 ], [ %16, %12 ]
  %15 = freeze i64 %14
  %16 = udiv i64 %15, 10
  %17 = mul i64 %16, 10
  %18 = sub i64 %15, %17
  %19 = trunc nuw nsw i64 %18 to i8
  %20 = or disjoint i8 %19, 48
  %21 = add nsw i64 %13, -1
  %22 = getelementptr inbounds i8, ptr %3, i64 %13
  store i8 %20, ptr %22, align 1, !tbaa !6
  %23 = icmp ugt i64 %14, 9
  %24 = icmp sgt i64 %13, 0
  %25 = and i1 %24, %23
  br i1 %25, label %12, label %26, !llvm.loop !12

26:                                               ; preds = %12
  %27 = trunc nsw i64 %21 to i32
  br label %28

28:                                               ; preds = %8, %26
  %29 = phi i32 [ %9, %8 ], [ %27, %26 ]
  %30 = sub nsw i32 30, %29
  %31 = sext i32 %30 to i64
  %32 = sext i32 %29 to i64
  %33 = getelementptr inbounds i8, ptr %3, i64 %32
  %34 = getelementptr inbounds i8, ptr %33, i64 1
  tail call void @llvm.memmove.p0.p0.i64(ptr align 1 %3, ptr nonnull align 1 %34, i64 %31, i1 false)
  %35 = ptrtoint ptr %3 to i64
  %36 = insertvalue [2 x i64] poison, i64 %35, 0
  %37 = insertvalue [2 x i64] %36, i64 %31, 1
  ret [2 x i64] %37
}

; Function Attrs: mustprogress nofree nounwind memory(readwrite, argmem: none) uwtable(sync)
define [2 x i64] @_uint16_to_str(i16 noundef zeroext %0) local_unnamed_addr #5 {
  %2 = zext i16 %0 to i64
  %3 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #27
  %4 = getelementptr inbounds i8, ptr %3, i64 31
  store i8 0, ptr %4, align 1, !tbaa !6
  %5 = icmp eq i16 %0, 0
  br i1 %5, label %6, label %8

6:                                                ; preds = %1
  %7 = getelementptr inbounds i8, ptr %3, i64 30
  store i8 48, ptr %7, align 1, !tbaa !6
  br label %8

8:                                                ; preds = %6, %1
  %9 = phi i32 [ 29, %6 ], [ 30, %1 ]
  br i1 %5, label %28, label %10

10:                                               ; preds = %8
  %11 = zext nneg i32 %9 to i64
  br label %12

12:                                               ; preds = %12, %10
  %13 = phi i64 [ %11, %10 ], [ %21, %12 ]
  %14 = phi i64 [ %2, %10 ], [ %16, %12 ]
  %15 = freeze i64 %14
  %16 = udiv i64 %15, 10
  %17 = mul i64 %16, 10
  %18 = sub i64 %15, %17
  %19 = trunc nuw nsw i64 %18 to i8
  %20 = or disjoint i8 %19, 48
  %21 = add nsw i64 %13, -1
  %22 = getelementptr inbounds i8, ptr %3, i64 %13
  store i8 %20, ptr %22, align 1, !tbaa !6
  %23 = icmp ugt i64 %14, 9
  %24 = icmp sgt i64 %13, 0
  %25 = and i1 %24, %23
  br i1 %25, label %12, label %26, !llvm.loop !12

26:                                               ; preds = %12
  %27 = trunc nsw i64 %21 to i32
  br label %28

28:                                               ; preds = %8, %26
  %29 = phi i32 [ %9, %8 ], [ %27, %26 ]
  %30 = sub nsw i32 30, %29
  %31 = sext i32 %30 to i64
  %32 = sext i32 %29 to i64
  %33 = getelementptr inbounds i8, ptr %3, i64 %32
  %34 = getelementptr inbounds i8, ptr %33, i64 1
  tail call void @llvm.memmove.p0.p0.i64(ptr align 1 %3, ptr nonnull align 1 %34, i64 %31, i1 false)
  %35 = ptrtoint ptr %3 to i64
  %36 = insertvalue [2 x i64] poison, i64 %35, 0
  %37 = insertvalue [2 x i64] %36, i64 %31, 1
  ret [2 x i64] %37
}

; Function Attrs: mustprogress nofree nounwind memory(readwrite, argmem: none) uwtable(sync)
define [2 x i64] @_uint32_to_str(i32 noundef %0) local_unnamed_addr #5 {
  %2 = zext i32 %0 to i64
  %3 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #27
  %4 = getelementptr inbounds i8, ptr %3, i64 31
  store i8 0, ptr %4, align 1, !tbaa !6
  %5 = icmp eq i32 %0, 0
  br i1 %5, label %6, label %8

6:                                                ; preds = %1
  %7 = getelementptr inbounds i8, ptr %3, i64 30
  store i8 48, ptr %7, align 1, !tbaa !6
  br label %8

8:                                                ; preds = %6, %1
  %9 = phi i32 [ 29, %6 ], [ 30, %1 ]
  br i1 %5, label %28, label %10

10:                                               ; preds = %8
  %11 = zext nneg i32 %9 to i64
  br label %12

12:                                               ; preds = %12, %10
  %13 = phi i64 [ %11, %10 ], [ %21, %12 ]
  %14 = phi i64 [ %2, %10 ], [ %16, %12 ]
  %15 = freeze i64 %14
  %16 = udiv i64 %15, 10
  %17 = mul i64 %16, 10
  %18 = sub i64 %15, %17
  %19 = trunc nuw nsw i64 %18 to i8
  %20 = or disjoint i8 %19, 48
  %21 = add nsw i64 %13, -1
  %22 = getelementptr inbounds i8, ptr %3, i64 %13
  store i8 %20, ptr %22, align 1, !tbaa !6
  %23 = icmp ugt i64 %14, 9
  %24 = icmp sgt i64 %13, 0
  %25 = and i1 %24, %23
  br i1 %25, label %12, label %26, !llvm.loop !12

26:                                               ; preds = %12
  %27 = trunc nsw i64 %21 to i32
  br label %28

28:                                               ; preds = %8, %26
  %29 = phi i32 [ %9, %8 ], [ %27, %26 ]
  %30 = sub nsw i32 30, %29
  %31 = sext i32 %30 to i64
  %32 = sext i32 %29 to i64
  %33 = getelementptr inbounds i8, ptr %3, i64 %32
  %34 = getelementptr inbounds i8, ptr %33, i64 1
  tail call void @llvm.memmove.p0.p0.i64(ptr align 1 %3, ptr nonnull align 1 %34, i64 %31, i1 false)
  %35 = ptrtoint ptr %3 to i64
  %36 = insertvalue [2 x i64] poison, i64 %35, 0
  %37 = insertvalue [2 x i64] %36, i64 %31, 1
  ret [2 x i64] %37
}

; Function Attrs: mustprogress nofree nounwind memory(readwrite, argmem: none) uwtable(sync)
define [2 x i64] @_uint64_to_str(i64 noundef %0) local_unnamed_addr #5 {
  %2 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #27
  %3 = getelementptr inbounds i8, ptr %2, i64 31
  store i8 0, ptr %3, align 1, !tbaa !6
  %4 = icmp eq i64 %0, 0
  br i1 %4, label %5, label %7

5:                                                ; preds = %1
  %6 = getelementptr inbounds i8, ptr %2, i64 30
  store i8 48, ptr %6, align 1, !tbaa !6
  br label %7

7:                                                ; preds = %5, %1
  %8 = phi i32 [ 29, %5 ], [ 30, %1 ]
  br i1 %4, label %27, label %9

9:                                                ; preds = %7
  %10 = zext nneg i32 %8 to i64
  br label %11

11:                                               ; preds = %11, %9
  %12 = phi i64 [ %10, %9 ], [ %20, %11 ]
  %13 = phi i64 [ %0, %9 ], [ %15, %11 ]
  %14 = freeze i64 %13
  %15 = udiv i64 %14, 10
  %16 = mul i64 %15, 10
  %17 = sub i64 %14, %16
  %18 = trunc nuw nsw i64 %17 to i8
  %19 = or disjoint i8 %18, 48
  %20 = add nsw i64 %12, -1
  %21 = getelementptr inbounds i8, ptr %2, i64 %12
  store i8 %19, ptr %21, align 1, !tbaa !6
  %22 = icmp ugt i64 %13, 9
  %23 = icmp sgt i64 %12, 0
  %24 = and i1 %23, %22
  br i1 %24, label %11, label %25, !llvm.loop !12

25:                                               ; preds = %11
  %26 = trunc nsw i64 %20 to i32
  br label %27

27:                                               ; preds = %7, %25
  %28 = phi i32 [ %8, %7 ], [ %26, %25 ]
  %29 = sub nsw i32 30, %28
  %30 = sext i32 %29 to i64
  %31 = sext i32 %28 to i64
  %32 = getelementptr inbounds i8, ptr %2, i64 %31
  %33 = getelementptr inbounds i8, ptr %32, i64 1
  tail call void @llvm.memmove.p0.p0.i64(ptr align 1 %2, ptr nonnull align 1 %33, i64 %30, i1 false)
  %34 = ptrtoint ptr %2 to i64
  %35 = insertvalue [2 x i64] poison, i64 %34, 0
  %36 = insertvalue [2 x i64] %35, i64 %30, 1
  ret [2 x i64] %36
}

; Function Attrs: mustprogress nofree nounwind uwtable(sync)
define [2 x i64] @_float32_to_str(float noundef %0) local_unnamed_addr #6 {
  %2 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #27
  %3 = fpext float %0 to double
  %4 = tail call i32 (ptr, i64, ptr, ...) @snprintf(ptr noundef nonnull dereferenceable(1) %2, i64 noundef 32, ptr noundef nonnull @.str, double noundef %3) #26
  %5 = tail call i32 @llvm.smax.i32(i32 %4, i32 0)
  %6 = zext nneg i32 %5 to i64
  %7 = ptrtoint ptr %2 to i64
  %8 = insertvalue [2 x i64] poison, i64 %7, 0
  %9 = insertvalue [2 x i64] %8, i64 %6, 1
  ret [2 x i64] %9
}

; Function Attrs: mustprogress nofree nounwind willreturn allockind("alloc,uninitialized") allocsize(0) memory(inaccessiblemem: readwrite)
declare noalias noundef ptr @malloc(i64 noundef) local_unnamed_addr #7

; Function Attrs: nofree nounwind
declare noundef i32 @snprintf(ptr noalias nocapture noundef writeonly, i64 noundef, ptr nocapture noundef readonly, ...) local_unnamed_addr #8

; Function Attrs: mustprogress nofree nounwind uwtable(sync)
define [2 x i64] @_float64_to_str(double noundef %0) local_unnamed_addr #6 {
  %2 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #27
  %3 = tail call i32 (ptr, i64, ptr, ...) @snprintf(ptr noundef nonnull dereferenceable(1) %2, i64 noundef 32, ptr noundef nonnull @.str, double noundef %0) #26
  %4 = tail call i32 @llvm.smax.i32(i32 %3, i32 0)
  %5 = zext nneg i32 %4 to i64
  %6 = ptrtoint ptr %2 to i64
  %7 = insertvalue [2 x i64] poison, i64 %6, 0
  %8 = insertvalue [2 x i64] %7, i64 %5, 1
  ret [2 x i64] %8
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable(sync)
define [2 x i64] @_bool_to_str(i1 noundef zeroext %0) local_unnamed_addr #9 {
  %2 = select i1 %0, i64 4, i64 5
  %3 = select i1 %0, i64 ptrtoint (ptr @.str.1 to i64), i64 ptrtoint (ptr @.str.2 to i64)
  %4 = insertvalue [2 x i64] poison, i64 %3, 0
  %5 = insertvalue [2 x i64] %4, i64 %2, 1
  ret [2 x i64] %5
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable(sync)
define [2 x i64] @_str_to_str([2 x i64] returned %0) local_unnamed_addr #9 {
  ret [2 x i64] %0
}

; Function Attrs: mustprogress nocallback nofree nounwind willreturn memory(argmem: readwrite)
declare void @llvm.memcpy.p0.p0.i64(ptr noalias nocapture writeonly, ptr noalias nocapture readonly, i64, i1 immarg) #10

; Function Attrs: mustprogress noreturn uwtable(sync)
define void @cy_throw(ptr noundef readonly %0) local_unnamed_addr #11 {
  %2 = icmp eq ptr %0, null
  %3 = tail call ptr @__cxa_allocate_exception(i64 32) #26
  br i1 %2, label %4, label %5

4:                                                ; preds = %1
  tail call void @llvm.memset.p0.i64(ptr noundef nonnull align 16 dereferenceable(32) %3, i8 0, i64 32, i1 false)
  tail call void @__cxa_throw(ptr %3, ptr nonnull @_ZTI20cy_runtime_exception, ptr null) #28
  unreachable

5:                                                ; preds = %1
  %6 = load i64, ptr %0, align 8, !tbaa !13
  store i64 %6, ptr %3, align 16, !tbaa !18
  %7 = getelementptr inbounds i8, ptr %3, i64 8
  %8 = getelementptr inbounds i8, ptr %0, i64 8
  %9 = load ptr, ptr %8, align 8, !tbaa !20
  store ptr %9, ptr %7, align 8, !tbaa !21
  %10 = getelementptr inbounds i8, ptr %3, i64 16
  %11 = getelementptr inbounds i8, ptr %0, i64 16
  %12 = load i64, ptr %11, align 8, !tbaa !22
  store i64 %12, ptr %10, align 16, !tbaa !23
  %13 = getelementptr inbounds i8, ptr %3, i64 24
  %14 = getelementptr inbounds i8, ptr %0, i64 24
  %15 = load ptr, ptr %14, align 8, !tbaa !24
  store ptr %15, ptr %13, align 8, !tbaa !25
  tail call void @__cxa_throw(ptr nonnull %3, ptr nonnull @_ZTI20cy_runtime_exception, ptr null) #28
  unreachable
}

declare ptr @__cxa_allocate_exception(i64) local_unnamed_addr

; Function Attrs: mustprogress nocallback nofree nounwind willreturn memory(argmem: write)
declare void @llvm.memset.p0.i64(ptr nocapture writeonly, i8, i64, i1 immarg) #12

declare void @__cxa_throw(ptr, ptr, ptr) local_unnamed_addr

; Function Attrs: mustprogress noreturn uwtable(sync)
define void @cy_rethrow(ptr nocapture noundef readnone %0) local_unnamed_addr #11 {
  tail call void @__cxa_rethrow() #28
  unreachable
}

declare void @__cxa_rethrow() local_unnamed_addr

; Function Attrs: mustprogress uwtable(sync)
define ptr @cy_begin_catch(ptr noundef %0) local_unnamed_addr #0 {
  %2 = tail call ptr @__cxa_begin_catch(ptr noundef %0)
  ret ptr %2
}

declare ptr @__cxa_begin_catch(ptr noundef) local_unnamed_addr #1

; Function Attrs: mustprogress uwtable(sync)
define void @cy_end_catch() local_unnamed_addr #0 {
  tail call void @__cxa_end_catch()
  ret void
}

declare void @__cxa_end_catch() local_unnamed_addr #1

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(argmem: read) uwtable(sync)
define i64 @cy_caught_exception_type_id(ptr noundef readonly %0) local_unnamed_addr #13 {
  %2 = icmp eq ptr %0, null
  br i1 %2, label %5, label %3

3:                                                ; preds = %1
  %4 = load i64, ptr %0, align 8, !tbaa !18
  br label %5

5:                                                ; preds = %1, %3
  %6 = phi i64 [ %4, %3 ], [ 0, %1 ]
  ret i64 %6
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(argmem: read) uwtable(sync)
define ptr @cy_caught_exception_message_ptr(ptr noundef readonly %0) local_unnamed_addr #13 {
  %2 = icmp eq ptr %0, null
  br i1 %2, label %6, label %3

3:                                                ; preds = %1
  %4 = getelementptr inbounds i8, ptr %0, i64 8
  %5 = load ptr, ptr %4, align 8, !tbaa !21
  br label %6

6:                                                ; preds = %1, %3
  %7 = phi ptr [ %5, %3 ], [ null, %1 ]
  ret ptr %7
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(argmem: read) uwtable(sync)
define i64 @cy_caught_exception_message_len(ptr noundef readonly %0) local_unnamed_addr #13 {
  %2 = icmp eq ptr %0, null
  br i1 %2, label %6, label %3

3:                                                ; preds = %1
  %4 = getelementptr inbounds i8, ptr %0, i64 16
  %5 = load i64, ptr %4, align 8, !tbaa !23
  br label %6

6:                                                ; preds = %1, %3
  %7 = phi i64 [ %5, %3 ], [ 0, %1 ]
  ret i64 %7
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(argmem: read) uwtable(sync)
define ptr @cy_caught_exception_payload(ptr noundef readonly %0) local_unnamed_addr #13 {
  %2 = icmp eq ptr %0, null
  br i1 %2, label %6, label %3

3:                                                ; preds = %1
  %4 = getelementptr inbounds i8, ptr %0, i64 24
  %5 = load ptr, ptr %4, align 8, !tbaa !25
  br label %6

6:                                                ; preds = %1, %3
  %7 = phi ptr [ %5, %3 ], [ null, %1 ]
  ret ptr %7
}

; Function Attrs: mustprogress uwtable(sync)
define i32 @__cy_personality_v0(i32 noundef %0, i32 noundef %1, i64 noundef %2, ptr noundef %3, ptr noundef %4) local_unnamed_addr #0 {
  %6 = tail call i32 @__gxx_personality_v0(i32 noundef %0, i32 noundef %1, i64 noundef %2, ptr noundef %3, ptr noundef %4)
  ret i32 %6
}

declare i32 @__gxx_personality_v0(i32 noundef, i32 noundef, i64 noundef, ptr noundef, ptr noundef) local_unnamed_addr #1

; Function Attrs: mustprogress uwtable(sync)
define noundef ptr @cy_dict_create(i64 noundef %0, i64 noundef %1, i64 noundef %2, ptr noundef %3, ptr noundef %4, ptr noundef %5) local_unnamed_addr #0 {
  %7 = icmp slt i64 %0, 1
  %8 = icmp slt i64 %1, 1
  %9 = or i1 %7, %8
  br i1 %9, label %10, label %11

10:                                               ; preds = %6
  tail call void @abort() #29
  unreachable

11:                                               ; preds = %6
  %12 = tail call dereferenceable_or_null(88) ptr @malloc(i64 noundef 88) #27
  %13 = icmp eq ptr %12, null
  br i1 %13, label %14, label %15

14:                                               ; preds = %11
  tail call void @abort() #29
  unreachable

15:                                               ; preds = %11
  %16 = getelementptr inbounds i8, ptr %12, i64 40
  tail call void @llvm.memset.p0.i64(ptr noundef nonnull align 8 dereferenceable(40) %12, i8 0, i64 40, i1 false)
  store i64 %0, ptr %16, align 8, !tbaa !26
  %17 = getelementptr inbounds i8, ptr %12, i64 48
  store i64 %1, ptr %17, align 8, !tbaa !28
  %18 = getelementptr inbounds i8, ptr %12, i64 56
  store i64 %2, ptr %18, align 8, !tbaa !29
  %19 = getelementptr inbounds i8, ptr %12, i64 64
  store ptr %3, ptr %19, align 8, !tbaa !30
  %20 = getelementptr inbounds i8, ptr %12, i64 72
  store ptr %4, ptr %20, align 8, !tbaa !31
  %21 = getelementptr inbounds i8, ptr %12, i64 80
  store ptr %5, ptr %21, align 8, !tbaa !32
  tail call fastcc void @_ZL15cy_dict_reserveP14cy_dict_impl_tx(ptr noundef nonnull %12, i64 noundef 1)
  ret ptr %12
}

; Function Attrs: cold noreturn nounwind
declare void @abort() local_unnamed_addr #14

; Function Attrs: mustprogress uwtable(sync)
define internal fastcc void @_ZL15cy_dict_reserveP14cy_dict_impl_tx(ptr noundef %0, i64 noundef %1) unnamed_addr #0 {
  %3 = getelementptr inbounds i8, ptr %0, i64 32
  %4 = load i64, ptr %3, align 8, !tbaa !33
  %5 = icmp eq i64 %4, 0
  br i1 %5, label %10, label %6

6:                                                ; preds = %2
  %7 = mul nsw i64 %1, 3
  %8 = shl nsw i64 %4, 1
  %9 = icmp slt i64 %7, %8
  br i1 %9, label %66, label %10

10:                                               ; preds = %6, %2
  %11 = load ptr, ptr %0, align 8, !tbaa !34
  %12 = getelementptr inbounds i8, ptr %0, i64 8
  %13 = load ptr, ptr %12, align 8, !tbaa !35
  %14 = getelementptr inbounds i8, ptr %0, i64 16
  %15 = load ptr, ptr %14, align 8, !tbaa !36
  %16 = shl nsw i64 %4, 1
  %17 = select i1 %5, i64 8, i64 %16
  %18 = mul nsw i64 %1, 3
  %19 = shl nsw i64 %17, 1
  %20 = icmp slt i64 %18, %19
  br i1 %20, label %28, label %21

21:                                               ; preds = %10, %21
  %22 = phi i64 [ %26, %21 ], [ %19, %10 ]
  %23 = phi i64 [ %25, %21 ], [ %17, %10 ]
  %24 = icmp eq i64 %23, 0
  %25 = select i1 %24, i64 8, i64 %22
  %26 = shl nsw i64 %25, 1
  %27 = icmp slt i64 %18, %26
  br i1 %27, label %28, label %21, !llvm.loop !37

28:                                               ; preds = %21, %10
  %29 = phi i64 [ %17, %10 ], [ %25, %21 ]
  store i64 %29, ptr %3, align 8, !tbaa !33
  %30 = getelementptr inbounds i8, ptr %0, i64 40
  %31 = load i64, ptr %30, align 8, !tbaa !26
  %32 = tail call ptr @calloc(i64 noundef %29, i64 noundef %31) #30
  store ptr %32, ptr %0, align 8, !tbaa !34
  %33 = getelementptr inbounds i8, ptr %0, i64 48
  %34 = load i64, ptr %33, align 8, !tbaa !28
  %35 = tail call ptr @calloc(i64 noundef %29, i64 noundef %34) #30
  store ptr %35, ptr %12, align 8, !tbaa !35
  %36 = tail call ptr @calloc(i64 noundef %29, i64 noundef 1) #30
  store ptr %36, ptr %14, align 8, !tbaa !36
  %37 = icmp eq ptr %32, null
  br i1 %37, label %42, label %38

38:                                               ; preds = %28
  %39 = icmp eq ptr %35, null
  %40 = icmp eq ptr %36, null
  %41 = or i1 %39, %40
  br i1 %41, label %42, label %43

42:                                               ; preds = %38, %28
  tail call void @abort() #29
  unreachable

43:                                               ; preds = %38
  %44 = getelementptr inbounds i8, ptr %0, i64 24
  %45 = load i64, ptr %44, align 8, !tbaa !38
  store i64 0, ptr %44, align 8, !tbaa !38
  %46 = icmp sgt i64 %4, 0
  br i1 %46, label %47, label %49

47:                                               ; preds = %43
  %48 = icmp eq ptr %15, null
  br label %50

49:                                               ; preds = %63, %43
  store i64 %45, ptr %44, align 8, !tbaa !38
  tail call void @free(ptr noundef %11)
  tail call void @free(ptr noundef %13)
  tail call void @free(ptr noundef %15)
  br label %66

50:                                               ; preds = %47, %63
  %51 = phi i64 [ 0, %47 ], [ %64, %63 ]
  br i1 %48, label %63, label %52

52:                                               ; preds = %50
  %53 = getelementptr inbounds i8, ptr %15, i64 %51
  %54 = load i8, ptr %53, align 1, !tbaa !6
  %55 = icmp eq i8 %54, 1
  br i1 %55, label %56, label %63

56:                                               ; preds = %52
  %57 = load i64, ptr %30, align 8, !tbaa !26
  %58 = mul nsw i64 %57, %51
  %59 = getelementptr inbounds i8, ptr %11, i64 %58
  %60 = load i64, ptr %33, align 8, !tbaa !28
  %61 = mul nsw i64 %60, %51
  %62 = getelementptr inbounds i8, ptr %13, i64 %61
  tail call void @cy_dict_set(ptr noundef nonnull %0, ptr noundef %59, ptr noundef %62)
  br label %63

63:                                               ; preds = %50, %52, %56
  %64 = add nuw nsw i64 %51, 1
  %65 = icmp eq i64 %64, %4
  br i1 %65, label %49, label %50, !llvm.loop !39

66:                                               ; preds = %6, %49
  ret void
}

; Function Attrs: mustprogress uwtable(sync)
define void @cy_dict_free(ptr noundef %0) local_unnamed_addr #0 {
  %2 = icmp eq ptr %0, null
  br i1 %2, label %35, label %3

3:                                                ; preds = %1
  %4 = load ptr, ptr %0, align 8, !tbaa !34
  %5 = getelementptr inbounds i8, ptr %0, i64 16
  %6 = load ptr, ptr %5, align 8, !tbaa !36
  %7 = getelementptr inbounds i8, ptr %0, i64 32
  %8 = load i64, ptr %7, align 8, !tbaa !33
  %9 = getelementptr inbounds i8, ptr %0, i64 40
  %10 = load i64, ptr %9, align 8, !tbaa !26
  %11 = getelementptr inbounds i8, ptr %0, i64 80
  %12 = load ptr, ptr %11, align 8, !tbaa !32
  %13 = icmp ne ptr %12, null
  %14 = icmp sgt i64 %8, 0
  %15 = and i1 %14, %13
  br i1 %15, label %16, label %30

16:                                               ; preds = %3
  %17 = icmp eq ptr %6, null
  br label %18

18:                                               ; preds = %27, %16
  %19 = phi i64 [ 0, %16 ], [ %28, %27 ]
  br i1 %17, label %27, label %20

20:                                               ; preds = %18
  %21 = getelementptr inbounds i8, ptr %6, i64 %19
  %22 = load i8, ptr %21, align 1, !tbaa !6
  %23 = icmp eq i8 %22, 1
  br i1 %23, label %24, label %27

24:                                               ; preds = %20
  %25 = mul nsw i64 %19, %10
  %26 = getelementptr inbounds i8, ptr %4, i64 %25
  tail call void %12(ptr noundef %26)
  br label %27

27:                                               ; preds = %24, %20, %18
  %28 = add nuw nsw i64 %19, 1
  %29 = icmp eq i64 %28, %8
  br i1 %29, label %30, label %18, !llvm.loop !40

30:                                               ; preds = %27, %3
  %31 = load ptr, ptr %0, align 8, !tbaa !34
  tail call void @free(ptr noundef %31)
  %32 = getelementptr inbounds i8, ptr %0, i64 8
  %33 = load ptr, ptr %32, align 8, !tbaa !35
  tail call void @free(ptr noundef %33)
  %34 = load ptr, ptr %5, align 8, !tbaa !36
  tail call void @free(ptr noundef %34)
  tail call void @free(ptr noundef %0)
  br label %35

35:                                               ; preds = %1, %30
  ret void
}

; Function Attrs: mustprogress nounwind willreturn allockind("free") memory(argmem: readwrite, inaccessiblemem: readwrite)
declare void @free(ptr allocptr nocapture noundef) local_unnamed_addr #15

; Function Attrs: mustprogress uwtable(sync)
define void @cy_dict_set(ptr noundef %0, ptr noundef %1, ptr noundef readonly %2) local_unnamed_addr #0 {
  %4 = alloca i64, align 8
  %5 = icmp ne ptr %0, null
  %6 = icmp ne ptr %1, null
  %7 = and i1 %5, %6
  %8 = icmp ne ptr %2, null
  %9 = and i1 %7, %8
  br i1 %9, label %11, label %10

10:                                               ; preds = %3
  tail call void @abort() #29
  unreachable

11:                                               ; preds = %3
  %12 = getelementptr inbounds i8, ptr %0, i64 24
  %13 = load i64, ptr %12, align 8, !tbaa !38
  %14 = add nsw i64 %13, 1
  tail call fastcc void @_ZL15cy_dict_reserveP14cy_dict_impl_tx(ptr noundef nonnull %0, i64 noundef %14)
  call void @llvm.lifetime.start.p0(i64 8, ptr nonnull %4) #26
  store i64 0, ptr %4, align 8, !tbaa !41
  %15 = load ptr, ptr %0, align 8, !tbaa !34
  %16 = getelementptr inbounds i8, ptr %0, i64 16
  %17 = load ptr, ptr %16, align 8, !tbaa !36
  %18 = getelementptr inbounds i8, ptr %0, i64 32
  %19 = load i64, ptr %18, align 8, !tbaa !33
  %20 = getelementptr inbounds i8, ptr %0, i64 40
  %21 = load i64, ptr %20, align 8, !tbaa !26
  %22 = getelementptr inbounds i8, ptr %0, i64 56
  %23 = load i64, ptr %22, align 8, !tbaa !29
  %24 = getelementptr inbounds i8, ptr %0, i64 64
  %25 = load ptr, ptr %24, align 8, !tbaa !30
  %26 = getelementptr inbounds i8, ptr %0, i64 72
  %27 = load ptr, ptr %26, align 8, !tbaa !31
  %28 = call fastcc i64 @_ZL13cy_probe_slotPcPhxxxPFyPKvEPFxS2_S2_ES2_Px(ptr noundef %15, ptr noundef %17, i64 noundef %19, i64 noundef %21, i64 noundef %23, ptr noundef %25, ptr noundef %27, ptr noundef nonnull %1, ptr noundef nonnull %4)
  %29 = load i64, ptr %4, align 8, !tbaa !41
  %30 = icmp eq i64 %29, 0
  br i1 %30, label %31, label %40

31:                                               ; preds = %11
  %32 = load ptr, ptr %0, align 8, !tbaa !34
  %33 = load i64, ptr %20, align 8, !tbaa !26
  %34 = mul nsw i64 %33, %28
  %35 = getelementptr inbounds i8, ptr %32, i64 %34
  tail call void @llvm.memcpy.p0.p0.i64(ptr align 1 %35, ptr nonnull align 1 %1, i64 %33, i1 false)
  %36 = load ptr, ptr %16, align 8, !tbaa !36
  %37 = getelementptr inbounds i8, ptr %36, i64 %28
  store i8 1, ptr %37, align 1, !tbaa !6
  %38 = load i64, ptr %12, align 8, !tbaa !38
  %39 = add nsw i64 %38, 1
  store i64 %39, ptr %12, align 8, !tbaa !38
  br label %40

40:                                               ; preds = %31, %11
  %41 = getelementptr inbounds i8, ptr %0, i64 8
  %42 = load ptr, ptr %41, align 8, !tbaa !35
  %43 = getelementptr inbounds i8, ptr %0, i64 48
  %44 = load i64, ptr %43, align 8, !tbaa !28
  %45 = mul nsw i64 %44, %28
  %46 = getelementptr inbounds i8, ptr %42, i64 %45
  tail call void @llvm.memcpy.p0.p0.i64(ptr align 1 %46, ptr nonnull align 1 %2, i64 %44, i1 false)
  call void @llvm.lifetime.end.p0(i64 8, ptr nonnull %4) #26
  ret void
}

; Function Attrs: mustprogress uwtable(sync)
define internal fastcc i64 @_ZL13cy_probe_slotPcPhxxxPFyPKvEPFxS2_S2_ES2_Px(ptr noundef %0, ptr nocapture noundef readonly %1, i64 noundef %2, i64 noundef %3, i64 noundef %4, ptr noundef readonly %5, ptr noundef readonly %6, ptr noundef %7, ptr nocapture noundef writeonly %8) unnamed_addr #0 {
  %10 = icmp eq ptr %5, null
  br i1 %10, label %13, label %11

11:                                               ; preds = %9
  %12 = tail call i64 %5(ptr noundef %7)
  br label %49

13:                                               ; preds = %9
  %14 = icmp eq i64 %4, 1
  br i1 %14, label %15, label %37

15:                                               ; preds = %13
  %16 = load ptr, ptr %7, align 8, !tbaa !42
  %17 = icmp eq ptr %16, null
  br i1 %17, label %18, label %23

18:                                               ; preds = %15
  %19 = getelementptr inbounds i8, ptr %7, i64 8
  %20 = load i64, ptr %19, align 8, !tbaa !44
  %21 = icmp eq i64 %20, 0
  br i1 %21, label %23, label %22

22:                                               ; preds = %18
  tail call void @abort() #29
  unreachable

23:                                               ; preds = %18, %15
  %24 = getelementptr inbounds i8, ptr %7, i64 8
  %25 = load i64, ptr %24, align 8, !tbaa !44
  %26 = icmp sgt i64 %25, 0
  br i1 %26, label %27, label %49

27:                                               ; preds = %23, %27
  %28 = phi i64 [ %35, %27 ], [ 0, %23 ]
  %29 = phi i64 [ %34, %27 ], [ 1469598103934665603, %23 ]
  %30 = getelementptr inbounds i8, ptr %16, i64 %28
  %31 = load i8, ptr %30, align 1, !tbaa !6
  %32 = zext i8 %31 to i64
  %33 = xor i64 %29, %32
  %34 = mul i64 %33, 1099511628211
  %35 = add nuw nsw i64 %28, 1
  %36 = icmp eq i64 %35, %25
  br i1 %36, label %49, label %27, !llvm.loop !45

37:                                               ; preds = %13
  %38 = icmp sgt i64 %3, 0
  br i1 %38, label %39, label %49

39:                                               ; preds = %37, %39
  %40 = phi i64 [ %47, %39 ], [ 0, %37 ]
  %41 = phi i64 [ %46, %39 ], [ 1469598103934665603, %37 ]
  %42 = getelementptr inbounds i8, ptr %7, i64 %40
  %43 = load i8, ptr %42, align 1, !tbaa !6
  %44 = zext i8 %43 to i64
  %45 = xor i64 %41, %44
  %46 = mul i64 %45, 1099511628211
  %47 = add nuw nsw i64 %40, 1
  %48 = icmp eq i64 %47, %3
  br i1 %48, label %49, label %39, !llvm.loop !45

49:                                               ; preds = %39, %27, %37, %23, %11
  %50 = phi i64 [ %12, %11 ], [ 1469598103934665603, %23 ], [ 1469598103934665603, %37 ], [ %34, %27 ], [ %46, %39 ]
  %51 = tail call i64 @llvm.umax.i64(i64 %50, i64 1)
  %52 = urem i64 %51, %2
  %53 = icmp sgt i64 %2, 0
  br i1 %53, label %54, label %110

54:                                               ; preds = %49
  %55 = icmp eq ptr %6, null
  %56 = icmp eq i64 %4, 1
  %57 = getelementptr inbounds i8, ptr %7, i64 8
  br label %58

58:                                               ; preds = %54, %106
  %59 = phi i1 [ true, %54 ], [ %108, %106 ]
  %60 = phi i64 [ undef, %54 ], [ %105, %106 ]
  %61 = phi i64 [ 0, %54 ], [ %107, %106 ]
  %62 = phi i64 [ -1, %54 ], [ %103, %106 ]
  %63 = add nuw nsw i64 %61, %52
  %64 = urem i64 %63, %2
  %65 = getelementptr inbounds i8, ptr %1, i64 %64
  %66 = load i8, ptr %65, align 1, !tbaa !6
  switch i8 %66, label %73 [
    i8 0, label %67
    i8 2, label %70
  ]

67:                                               ; preds = %58
  store i64 0, ptr %8, align 8, !tbaa !41
  %68 = icmp slt i64 %62, 0
  %69 = select i1 %68, i64 %64, i64 %62
  br label %102

70:                                               ; preds = %58
  %71 = icmp slt i64 %62, 0
  %72 = select i1 %71, i64 %64, i64 %62
  br label %102

73:                                               ; preds = %58
  %74 = mul nsw i64 %64, %3
  %75 = getelementptr inbounds i8, ptr %0, i64 %74
  br i1 %55, label %79, label %76

76:                                               ; preds = %73
  %77 = tail call i64 %6(ptr noundef %75, ptr noundef %7)
  %78 = icmp ne i64 %77, 0
  br label %99

79:                                               ; preds = %73
  br i1 %56, label %80, label %96

80:                                               ; preds = %79
  %81 = getelementptr inbounds i8, ptr %75, i64 8
  %82 = load i64, ptr %81, align 8, !tbaa !44
  %83 = load i64, ptr %57, align 8, !tbaa !44
  %84 = icmp eq i64 %82, %83
  br i1 %84, label %85, label %102

85:                                               ; preds = %80
  %86 = icmp eq i64 %82, 0
  br i1 %86, label %101, label %87

87:                                               ; preds = %85
  %88 = load ptr, ptr %75, align 8, !tbaa !42
  %89 = icmp eq ptr %88, null
  br i1 %89, label %102, label %90

90:                                               ; preds = %87
  %91 = load ptr, ptr %7, align 8, !tbaa !42
  %92 = icmp eq ptr %91, null
  br i1 %92, label %102, label %93

93:                                               ; preds = %90
  %94 = tail call i32 @memcmp(ptr noundef nonnull %88, ptr noundef nonnull %91, i64 noundef %82)
  %95 = icmp eq i32 %94, 0
  br label %99

96:                                               ; preds = %79
  %97 = tail call i32 @memcmp(ptr noundef %75, ptr noundef %7, i64 noundef %3)
  %98 = icmp eq i32 %97, 0
  br label %99

99:                                               ; preds = %76, %93, %96
  %100 = phi i1 [ %78, %76 ], [ %98, %96 ], [ %95, %93 ]
  br i1 %100, label %101, label %102

101:                                              ; preds = %85, %99
  store i64 1, ptr %8, align 8, !tbaa !41
  br label %102

102:                                              ; preds = %80, %90, %87, %99, %101, %70, %67
  %103 = phi i64 [ %72, %70 ], [ %62, %101 ], [ %62, %67 ], [ %62, %99 ], [ %62, %87 ], [ %62, %90 ], [ %62, %80 ]
  %104 = phi i32 [ 4, %70 ], [ 1, %101 ], [ 1, %67 ], [ 0, %99 ], [ 0, %87 ], [ 0, %90 ], [ 0, %80 ]
  %105 = phi i64 [ %60, %70 ], [ %64, %101 ], [ %69, %67 ], [ %60, %99 ], [ %60, %87 ], [ %60, %90 ], [ %60, %80 ]
  switch i32 %104, label %110 [
    i32 0, label %106
    i32 4, label %106
  ]

106:                                              ; preds = %102, %102
  %107 = add nuw nsw i64 %61, 1
  %108 = icmp slt i64 %107, %2
  %109 = icmp eq i64 %107, %2
  br i1 %109, label %110, label %58, !llvm.loop !46

110:                                              ; preds = %102, %106, %49
  %111 = phi i1 [ %53, %49 ], [ %59, %102 ], [ %108, %106 ]
  %112 = phi i64 [ -1, %49 ], [ %103, %106 ], [ %103, %102 ]
  %113 = phi i64 [ undef, %49 ], [ %105, %106 ], [ %105, %102 ]
  br i1 %111, label %118, label %114

114:                                              ; preds = %110
  %115 = icmp sgt i64 %112, -1
  br i1 %115, label %116, label %117

116:                                              ; preds = %114
  store i64 0, ptr %8, align 8, !tbaa !41
  br label %118

117:                                              ; preds = %114
  tail call void @abort() #29
  unreachable

118:                                              ; preds = %110, %116
  %119 = phi i64 [ %112, %116 ], [ %113, %110 ]
  ret i64 %119
}

; Function Attrs: mustprogress uwtable(sync)
define ptr @cy_dict_get_ref(ptr noundef readonly %0, ptr noundef %1) local_unnamed_addr #0 {
  %3 = alloca i64, align 8
  %4 = icmp ne ptr %0, null
  %5 = icmp ne ptr %1, null
  %6 = and i1 %4, %5
  br i1 %6, label %8, label %7

7:                                                ; preds = %2
  tail call void @abort() #29
  unreachable

8:                                                ; preds = %2
  call void @llvm.lifetime.start.p0(i64 8, ptr nonnull %3) #26
  store i64 0, ptr %3, align 8, !tbaa !41
  %9 = load ptr, ptr %0, align 8, !tbaa !34
  %10 = getelementptr inbounds i8, ptr %0, i64 16
  %11 = load ptr, ptr %10, align 8, !tbaa !36
  %12 = getelementptr inbounds i8, ptr %0, i64 32
  %13 = load i64, ptr %12, align 8, !tbaa !33
  %14 = getelementptr inbounds i8, ptr %0, i64 40
  %15 = load i64, ptr %14, align 8, !tbaa !26
  %16 = getelementptr inbounds i8, ptr %0, i64 56
  %17 = load i64, ptr %16, align 8, !tbaa !29
  %18 = getelementptr inbounds i8, ptr %0, i64 64
  %19 = load ptr, ptr %18, align 8, !tbaa !30
  %20 = getelementptr inbounds i8, ptr %0, i64 72
  %21 = load ptr, ptr %20, align 8, !tbaa !31
  %22 = call fastcc i64 @_ZL13cy_probe_slotPcPhxxxPFyPKvEPFxS2_S2_ES2_Px(ptr noundef %9, ptr noundef %11, i64 noundef %13, i64 noundef %15, i64 noundef %17, ptr noundef %19, ptr noundef %21, ptr noundef nonnull %1, ptr noundef nonnull %3)
  %23 = load i64, ptr %3, align 8, !tbaa !41
  %24 = icmp eq i64 %23, 0
  br i1 %24, label %25, label %26

25:                                               ; preds = %8
  tail call void @abort() #29
  unreachable

26:                                               ; preds = %8
  %27 = getelementptr inbounds i8, ptr %0, i64 8
  %28 = load ptr, ptr %27, align 8, !tbaa !35
  %29 = getelementptr inbounds i8, ptr %0, i64 48
  %30 = load i64, ptr %29, align 8, !tbaa !28
  %31 = mul nsw i64 %30, %22
  %32 = getelementptr inbounds i8, ptr %28, i64 %31
  call void @llvm.lifetime.end.p0(i64 8, ptr nonnull %3) #26
  ret ptr %32
}

; Function Attrs: mustprogress nounwind uwtable(sync)
define ptr @cy_dict_key_ref(ptr noundef readonly %0, i64 noundef %1) local_unnamed_addr #2 {
  %3 = icmp eq ptr %0, null
  %4 = icmp slt i64 %1, 0
  %5 = or i1 %3, %4
  br i1 %5, label %17, label %6

6:                                                ; preds = %2
  %7 = getelementptr inbounds i8, ptr %0, i64 24
  %8 = load i64, ptr %7, align 8, !tbaa !38
  %9 = icmp sgt i64 %8, %1
  br i1 %9, label %10, label %17

10:                                               ; preds = %6
  %11 = getelementptr inbounds i8, ptr %0, i64 32
  %12 = load i64, ptr %11, align 8, !tbaa !33
  %13 = icmp sgt i64 %12, 0
  br i1 %13, label %14, label %40

14:                                               ; preds = %10
  %15 = getelementptr inbounds i8, ptr %0, i64 16
  %16 = load ptr, ptr %15, align 8, !tbaa !36
  br label %18

17:                                               ; preds = %6, %2
  tail call void @abort() #29
  unreachable

18:                                               ; preds = %14, %35
  %19 = phi i1 [ true, %14 ], [ %38, %35 ]
  %20 = phi i64 [ 0, %14 ], [ %37, %35 ]
  %21 = phi i64 [ 0, %14 ], [ %36, %35 ]
  %22 = getelementptr inbounds i8, ptr %16, i64 %20
  %23 = load i8, ptr %22, align 1, !tbaa !6
  %24 = icmp eq i8 %23, 1
  br i1 %24, label %25, label %35

25:                                               ; preds = %18
  %26 = icmp eq i64 %21, %1
  br i1 %26, label %27, label %33

27:                                               ; preds = %25
  %28 = load ptr, ptr %0, align 8, !tbaa !34
  %29 = getelementptr inbounds i8, ptr %0, i64 40
  %30 = load i64, ptr %29, align 8, !tbaa !26
  %31 = mul nsw i64 %30, %20
  %32 = getelementptr inbounds i8, ptr %28, i64 %31
  br label %40

33:                                               ; preds = %25
  %34 = add nsw i64 %21, 1
  br label %35

35:                                               ; preds = %18, %33
  %36 = phi i64 [ %34, %33 ], [ %21, %18 ]
  %37 = add nuw nsw i64 %20, 1
  %38 = icmp slt i64 %37, %12
  %39 = icmp eq i64 %37, %12
  br i1 %39, label %40, label %18, !llvm.loop !47

40:                                               ; preds = %35, %10, %27
  %41 = phi i1 [ %19, %27 ], [ %13, %10 ], [ %38, %35 ]
  %42 = phi ptr [ %32, %27 ], [ undef, %10 ], [ undef, %35 ]
  br i1 %41, label %44, label %43

43:                                               ; preds = %40
  tail call void @abort() #29
  unreachable

44:                                               ; preds = %40
  ret ptr %42
}

; Function Attrs: mustprogress nounwind uwtable(sync)
define ptr @cy_dict_value_ref(ptr noundef readonly %0, i64 noundef %1) local_unnamed_addr #2 {
  %3 = icmp eq ptr %0, null
  %4 = icmp slt i64 %1, 0
  %5 = or i1 %3, %4
  br i1 %5, label %17, label %6

6:                                                ; preds = %2
  %7 = getelementptr inbounds i8, ptr %0, i64 24
  %8 = load i64, ptr %7, align 8, !tbaa !38
  %9 = icmp sgt i64 %8, %1
  br i1 %9, label %10, label %17

10:                                               ; preds = %6
  %11 = getelementptr inbounds i8, ptr %0, i64 32
  %12 = load i64, ptr %11, align 8, !tbaa !33
  %13 = icmp sgt i64 %12, 0
  br i1 %13, label %14, label %41

14:                                               ; preds = %10
  %15 = getelementptr inbounds i8, ptr %0, i64 16
  %16 = load ptr, ptr %15, align 8, !tbaa !36
  br label %18

17:                                               ; preds = %6, %2
  tail call void @abort() #29
  unreachable

18:                                               ; preds = %14, %36
  %19 = phi i1 [ true, %14 ], [ %39, %36 ]
  %20 = phi i64 [ 0, %14 ], [ %38, %36 ]
  %21 = phi i64 [ 0, %14 ], [ %37, %36 ]
  %22 = getelementptr inbounds i8, ptr %16, i64 %20
  %23 = load i8, ptr %22, align 1, !tbaa !6
  %24 = icmp eq i8 %23, 1
  br i1 %24, label %25, label %36

25:                                               ; preds = %18
  %26 = icmp eq i64 %21, %1
  br i1 %26, label %27, label %34

27:                                               ; preds = %25
  %28 = getelementptr inbounds i8, ptr %0, i64 8
  %29 = load ptr, ptr %28, align 8, !tbaa !35
  %30 = getelementptr inbounds i8, ptr %0, i64 48
  %31 = load i64, ptr %30, align 8, !tbaa !28
  %32 = mul nsw i64 %31, %20
  %33 = getelementptr inbounds i8, ptr %29, i64 %32
  br label %41

34:                                               ; preds = %25
  %35 = add nsw i64 %21, 1
  br label %36

36:                                               ; preds = %18, %34
  %37 = phi i64 [ %35, %34 ], [ %21, %18 ]
  %38 = add nuw nsw i64 %20, 1
  %39 = icmp slt i64 %38, %12
  %40 = icmp eq i64 %38, %12
  br i1 %40, label %41, label %18, !llvm.loop !48

41:                                               ; preds = %36, %10, %27
  %42 = phi i1 [ %19, %27 ], [ %13, %10 ], [ %39, %36 ]
  %43 = phi ptr [ %33, %27 ], [ undef, %10 ], [ undef, %36 ]
  br i1 %42, label %45, label %44

44:                                               ; preds = %41
  tail call void @abort() #29
  unreachable

45:                                               ; preds = %41
  ret ptr %43
}

; Function Attrs: mustprogress uwtable(sync)
define range(i64 0, 2) i64 @cy_dict_contains(ptr noundef readonly %0, ptr noundef %1) local_unnamed_addr #0 {
  %3 = alloca i64, align 8
  %4 = icmp ne ptr %0, null
  %5 = icmp ne ptr %1, null
  %6 = and i1 %4, %5
  br i1 %6, label %8, label %7

7:                                                ; preds = %2
  tail call void @abort() #29
  unreachable

8:                                                ; preds = %2
  call void @llvm.lifetime.start.p0(i64 8, ptr nonnull %3) #26
  store i64 0, ptr %3, align 8, !tbaa !41
  %9 = load ptr, ptr %0, align 8, !tbaa !34
  %10 = getelementptr inbounds i8, ptr %0, i64 16
  %11 = load ptr, ptr %10, align 8, !tbaa !36
  %12 = getelementptr inbounds i8, ptr %0, i64 32
  %13 = load i64, ptr %12, align 8, !tbaa !33
  %14 = getelementptr inbounds i8, ptr %0, i64 40
  %15 = load i64, ptr %14, align 8, !tbaa !26
  %16 = getelementptr inbounds i8, ptr %0, i64 56
  %17 = load i64, ptr %16, align 8, !tbaa !29
  %18 = getelementptr inbounds i8, ptr %0, i64 64
  %19 = load ptr, ptr %18, align 8, !tbaa !30
  %20 = getelementptr inbounds i8, ptr %0, i64 72
  %21 = load ptr, ptr %20, align 8, !tbaa !31
  %22 = call fastcc i64 @_ZL13cy_probe_slotPcPhxxxPFyPKvEPFxS2_S2_ES2_Px(ptr noundef %9, ptr noundef %11, i64 noundef %13, i64 noundef %15, i64 noundef %17, ptr noundef %19, ptr noundef %21, ptr noundef nonnull %1, ptr noundef nonnull %3)
  %23 = load i64, ptr %3, align 8, !tbaa !41
  %24 = icmp ne i64 %23, 0
  %25 = zext i1 %24 to i64
  call void @llvm.lifetime.end.p0(i64 8, ptr nonnull %3) #26
  ret i64 %25
}

; Function Attrs: mustprogress uwtable(sync)
define range(i64 0, 2) i64 @cy_dict_remove(ptr noundef %0, ptr noundef %1) local_unnamed_addr #0 {
  %3 = alloca i64, align 8
  %4 = icmp ne ptr %0, null
  %5 = icmp ne ptr %1, null
  %6 = and i1 %4, %5
  br i1 %6, label %8, label %7

7:                                                ; preds = %2
  tail call void @abort() #29
  unreachable

8:                                                ; preds = %2
  call void @llvm.lifetime.start.p0(i64 8, ptr nonnull %3) #26
  store i64 0, ptr %3, align 8, !tbaa !41
  %9 = load ptr, ptr %0, align 8, !tbaa !34
  %10 = getelementptr inbounds i8, ptr %0, i64 16
  %11 = load ptr, ptr %10, align 8, !tbaa !36
  %12 = getelementptr inbounds i8, ptr %0, i64 32
  %13 = load i64, ptr %12, align 8, !tbaa !33
  %14 = getelementptr inbounds i8, ptr %0, i64 40
  %15 = load i64, ptr %14, align 8, !tbaa !26
  %16 = getelementptr inbounds i8, ptr %0, i64 56
  %17 = load i64, ptr %16, align 8, !tbaa !29
  %18 = getelementptr inbounds i8, ptr %0, i64 64
  %19 = load ptr, ptr %18, align 8, !tbaa !30
  %20 = getelementptr inbounds i8, ptr %0, i64 72
  %21 = load ptr, ptr %20, align 8, !tbaa !31
  %22 = call fastcc i64 @_ZL13cy_probe_slotPcPhxxxPFyPKvEPFxS2_S2_ES2_Px(ptr noundef %9, ptr noundef %11, i64 noundef %13, i64 noundef %15, i64 noundef %17, ptr noundef %19, ptr noundef %21, ptr noundef nonnull %1, ptr noundef nonnull %3)
  %23 = load i64, ptr %3, align 8, !tbaa !41
  %24 = icmp eq i64 %23, 0
  br i1 %24, label %40, label %25

25:                                               ; preds = %8
  %26 = getelementptr inbounds i8, ptr %0, i64 80
  %27 = load ptr, ptr %26, align 8, !tbaa !32
  %28 = icmp eq ptr %27, null
  br i1 %28, label %34, label %29

29:                                               ; preds = %25
  %30 = load ptr, ptr %0, align 8, !tbaa !34
  %31 = load i64, ptr %14, align 8, !tbaa !26
  %32 = mul nsw i64 %31, %22
  %33 = getelementptr inbounds i8, ptr %30, i64 %32
  tail call void %27(ptr noundef %33)
  br label %34

34:                                               ; preds = %29, %25
  %35 = load ptr, ptr %10, align 8, !tbaa !36
  %36 = getelementptr inbounds i8, ptr %35, i64 %22
  store i8 2, ptr %36, align 1, !tbaa !6
  %37 = getelementptr inbounds i8, ptr %0, i64 24
  %38 = load i64, ptr %37, align 8, !tbaa !38
  %39 = add nsw i64 %38, -1
  store i64 %39, ptr %37, align 8, !tbaa !38
  br label %40

40:                                               ; preds = %8, %34
  %41 = phi i64 [ 1, %34 ], [ 0, %8 ]
  call void @llvm.lifetime.end.p0(i64 8, ptr nonnull %3) #26
  ret i64 %41
}

; Function Attrs: mustprogress nounwind uwtable(sync)
define i64 @cy_dict_len(ptr noundef readonly %0) local_unnamed_addr #2 {
  %2 = icmp eq ptr %0, null
  br i1 %2, label %3, label %4

3:                                                ; preds = %1
  tail call void @abort() #29
  unreachable

4:                                                ; preds = %1
  %5 = getelementptr inbounds i8, ptr %0, i64 24
  %6 = load i64, ptr %5, align 8, !tbaa !38
  ret i64 %6
}

; Function Attrs: mustprogress uwtable(sync)
define noundef ptr @cy_set_create(i64 noundef %0, i64 noundef %1, ptr noundef %2, ptr noundef %3, ptr noundef %4) local_unnamed_addr #0 {
  %6 = icmp slt i64 %0, 1
  br i1 %6, label %7, label %8

7:                                                ; preds = %5
  tail call void @abort() #29
  unreachable

8:                                                ; preds = %5
  %9 = tail call dereferenceable_or_null(72) ptr @malloc(i64 noundef 72) #27
  %10 = icmp eq ptr %9, null
  br i1 %10, label %11, label %12

11:                                               ; preds = %8
  tail call void @abort() #29
  unreachable

12:                                               ; preds = %8
  %13 = getelementptr inbounds i8, ptr %9, i64 32
  tail call void @llvm.memset.p0.i64(ptr noundef nonnull align 8 dereferenceable(32) %9, i8 0, i64 32, i1 false)
  store i64 %0, ptr %13, align 8, !tbaa !49
  %14 = getelementptr inbounds i8, ptr %9, i64 40
  store i64 %1, ptr %14, align 8, !tbaa !51
  %15 = getelementptr inbounds i8, ptr %9, i64 48
  store ptr %2, ptr %15, align 8, !tbaa !52
  %16 = getelementptr inbounds i8, ptr %9, i64 56
  store ptr %3, ptr %16, align 8, !tbaa !53
  %17 = getelementptr inbounds i8, ptr %9, i64 64
  store ptr %4, ptr %17, align 8, !tbaa !54
  tail call fastcc void @_ZL14cy_set_reserveP13cy_set_impl_tx(ptr noundef nonnull %9, i64 noundef 1)
  ret ptr %9
}

; Function Attrs: mustprogress uwtable(sync)
define internal fastcc void @_ZL14cy_set_reserveP13cy_set_impl_tx(ptr noundef %0, i64 noundef %1) unnamed_addr #0 {
  %3 = getelementptr inbounds i8, ptr %0, i64 24
  %4 = load i64, ptr %3, align 8, !tbaa !55
  %5 = icmp eq i64 %4, 0
  br i1 %5, label %10, label %6

6:                                                ; preds = %2
  %7 = mul nsw i64 %1, 3
  %8 = shl nsw i64 %4, 1
  %9 = icmp slt i64 %7, %8
  br i1 %9, label %56, label %10

10:                                               ; preds = %6, %2
  %11 = load ptr, ptr %0, align 8, !tbaa !56
  %12 = getelementptr inbounds i8, ptr %0, i64 8
  %13 = load ptr, ptr %12, align 8, !tbaa !57
  %14 = shl nsw i64 %4, 1
  %15 = select i1 %5, i64 8, i64 %14
  %16 = mul nsw i64 %1, 3
  %17 = shl nsw i64 %15, 1
  %18 = icmp slt i64 %16, %17
  br i1 %18, label %26, label %19

19:                                               ; preds = %10, %19
  %20 = phi i64 [ %24, %19 ], [ %17, %10 ]
  %21 = phi i64 [ %23, %19 ], [ %15, %10 ]
  %22 = icmp eq i64 %21, 0
  %23 = select i1 %22, i64 8, i64 %20
  %24 = shl nsw i64 %23, 1
  %25 = icmp slt i64 %16, %24
  br i1 %25, label %26, label %19, !llvm.loop !58

26:                                               ; preds = %19, %10
  %27 = phi i64 [ %15, %10 ], [ %23, %19 ]
  store i64 %27, ptr %3, align 8, !tbaa !55
  %28 = getelementptr inbounds i8, ptr %0, i64 32
  %29 = load i64, ptr %28, align 8, !tbaa !49
  %30 = tail call ptr @calloc(i64 noundef %27, i64 noundef %29) #30
  store ptr %30, ptr %0, align 8, !tbaa !56
  %31 = tail call ptr @calloc(i64 noundef %27, i64 noundef 1) #30
  store ptr %31, ptr %12, align 8, !tbaa !57
  %32 = icmp eq ptr %30, null
  %33 = icmp eq ptr %31, null
  %34 = or i1 %32, %33
  br i1 %34, label %35, label %36

35:                                               ; preds = %26
  tail call void @abort() #29
  unreachable

36:                                               ; preds = %26
  %37 = getelementptr inbounds i8, ptr %0, i64 16
  %38 = load i64, ptr %37, align 8, !tbaa !59
  store i64 0, ptr %37, align 8, !tbaa !59
  %39 = icmp sgt i64 %4, 0
  br i1 %39, label %40, label %42

40:                                               ; preds = %36
  %41 = icmp eq ptr %13, null
  br label %43

42:                                               ; preds = %53, %36
  store i64 %38, ptr %37, align 8, !tbaa !59
  tail call void @free(ptr noundef %11)
  tail call void @free(ptr noundef %13)
  br label %56

43:                                               ; preds = %40, %53
  %44 = phi i64 [ 0, %40 ], [ %54, %53 ]
  br i1 %41, label %53, label %45

45:                                               ; preds = %43
  %46 = getelementptr inbounds i8, ptr %13, i64 %44
  %47 = load i8, ptr %46, align 1, !tbaa !6
  %48 = icmp eq i8 %47, 1
  br i1 %48, label %49, label %53

49:                                               ; preds = %45
  %50 = load i64, ptr %28, align 8, !tbaa !49
  %51 = mul nsw i64 %50, %44
  %52 = getelementptr inbounds i8, ptr %11, i64 %51
  tail call void @cy_set_add(ptr noundef nonnull %0, ptr noundef %52)
  br label %53

53:                                               ; preds = %43, %45, %49
  %54 = add nuw nsw i64 %44, 1
  %55 = icmp eq i64 %54, %4
  br i1 %55, label %42, label %43, !llvm.loop !60

56:                                               ; preds = %6, %42
  ret void
}

; Function Attrs: mustprogress uwtable(sync)
define void @cy_set_free(ptr noundef %0) local_unnamed_addr #0 {
  %2 = icmp eq ptr %0, null
  br i1 %2, label %33, label %3

3:                                                ; preds = %1
  %4 = load ptr, ptr %0, align 8, !tbaa !56
  %5 = getelementptr inbounds i8, ptr %0, i64 8
  %6 = load ptr, ptr %5, align 8, !tbaa !57
  %7 = getelementptr inbounds i8, ptr %0, i64 24
  %8 = load i64, ptr %7, align 8, !tbaa !55
  %9 = getelementptr inbounds i8, ptr %0, i64 32
  %10 = load i64, ptr %9, align 8, !tbaa !49
  %11 = getelementptr inbounds i8, ptr %0, i64 64
  %12 = load ptr, ptr %11, align 8, !tbaa !54
  %13 = icmp ne ptr %12, null
  %14 = icmp sgt i64 %8, 0
  %15 = and i1 %14, %13
  br i1 %15, label %16, label %30

16:                                               ; preds = %3
  %17 = icmp eq ptr %6, null
  br label %18

18:                                               ; preds = %27, %16
  %19 = phi i64 [ 0, %16 ], [ %28, %27 ]
  br i1 %17, label %27, label %20

20:                                               ; preds = %18
  %21 = getelementptr inbounds i8, ptr %6, i64 %19
  %22 = load i8, ptr %21, align 1, !tbaa !6
  %23 = icmp eq i8 %22, 1
  br i1 %23, label %24, label %27

24:                                               ; preds = %20
  %25 = mul nsw i64 %19, %10
  %26 = getelementptr inbounds i8, ptr %4, i64 %25
  tail call void %12(ptr noundef %26)
  br label %27

27:                                               ; preds = %24, %20, %18
  %28 = add nuw nsw i64 %19, 1
  %29 = icmp eq i64 %28, %8
  br i1 %29, label %30, label %18, !llvm.loop !40

30:                                               ; preds = %27, %3
  %31 = load ptr, ptr %0, align 8, !tbaa !56
  tail call void @free(ptr noundef %31)
  %32 = load ptr, ptr %5, align 8, !tbaa !57
  tail call void @free(ptr noundef %32)
  tail call void @free(ptr noundef %0)
  br label %33

33:                                               ; preds = %1, %30
  ret void
}

; Function Attrs: mustprogress uwtable(sync)
define void @cy_set_add(ptr noundef %0, ptr noundef %1) local_unnamed_addr #0 {
  %3 = alloca i64, align 8
  %4 = icmp ne ptr %0, null
  %5 = icmp ne ptr %1, null
  %6 = and i1 %4, %5
  br i1 %6, label %8, label %7

7:                                                ; preds = %2
  tail call void @abort() #29
  unreachable

8:                                                ; preds = %2
  %9 = getelementptr inbounds i8, ptr %0, i64 16
  %10 = load i64, ptr %9, align 8, !tbaa !59
  %11 = add nsw i64 %10, 1
  tail call fastcc void @_ZL14cy_set_reserveP13cy_set_impl_tx(ptr noundef nonnull %0, i64 noundef %11)
  call void @llvm.lifetime.start.p0(i64 8, ptr nonnull %3) #26
  store i64 0, ptr %3, align 8, !tbaa !41
  %12 = load ptr, ptr %0, align 8, !tbaa !56
  %13 = getelementptr inbounds i8, ptr %0, i64 8
  %14 = load ptr, ptr %13, align 8, !tbaa !57
  %15 = getelementptr inbounds i8, ptr %0, i64 24
  %16 = load i64, ptr %15, align 8, !tbaa !55
  %17 = getelementptr inbounds i8, ptr %0, i64 32
  %18 = load i64, ptr %17, align 8, !tbaa !49
  %19 = getelementptr inbounds i8, ptr %0, i64 40
  %20 = load i64, ptr %19, align 8, !tbaa !51
  %21 = getelementptr inbounds i8, ptr %0, i64 48
  %22 = load ptr, ptr %21, align 8, !tbaa !52
  %23 = getelementptr inbounds i8, ptr %0, i64 56
  %24 = load ptr, ptr %23, align 8, !tbaa !53
  %25 = call fastcc i64 @_ZL13cy_probe_slotPcPhxxxPFyPKvEPFxS2_S2_ES2_Px(ptr noundef %12, ptr noundef %14, i64 noundef %16, i64 noundef %18, i64 noundef %20, ptr noundef %22, ptr noundef %24, ptr noundef nonnull %1, ptr noundef nonnull %3)
  %26 = load i64, ptr %3, align 8, !tbaa !41
  %27 = icmp eq i64 %26, 0
  br i1 %27, label %28, label %37

28:                                               ; preds = %8
  %29 = load ptr, ptr %0, align 8, !tbaa !56
  %30 = load i64, ptr %17, align 8, !tbaa !49
  %31 = mul nsw i64 %30, %25
  %32 = getelementptr inbounds i8, ptr %29, i64 %31
  tail call void @llvm.memcpy.p0.p0.i64(ptr align 1 %32, ptr nonnull align 1 %1, i64 %30, i1 false)
  %33 = load ptr, ptr %13, align 8, !tbaa !57
  %34 = getelementptr inbounds i8, ptr %33, i64 %25
  store i8 1, ptr %34, align 1, !tbaa !6
  %35 = load i64, ptr %9, align 8, !tbaa !59
  %36 = add nsw i64 %35, 1
  store i64 %36, ptr %9, align 8, !tbaa !59
  br label %37

37:                                               ; preds = %28, %8
  call void @llvm.lifetime.end.p0(i64 8, ptr nonnull %3) #26
  ret void
}

; Function Attrs: mustprogress nounwind uwtable(sync)
define ptr @cy_set_elem_ref(ptr noundef readonly %0, i64 noundef %1) local_unnamed_addr #2 {
  %3 = icmp eq ptr %0, null
  %4 = icmp slt i64 %1, 0
  %5 = or i1 %3, %4
  br i1 %5, label %17, label %6

6:                                                ; preds = %2
  %7 = getelementptr inbounds i8, ptr %0, i64 16
  %8 = load i64, ptr %7, align 8, !tbaa !59
  %9 = icmp sgt i64 %8, %1
  br i1 %9, label %10, label %17

10:                                               ; preds = %6
  %11 = getelementptr inbounds i8, ptr %0, i64 24
  %12 = load i64, ptr %11, align 8, !tbaa !55
  %13 = icmp sgt i64 %12, 0
  br i1 %13, label %14, label %40

14:                                               ; preds = %10
  %15 = getelementptr inbounds i8, ptr %0, i64 8
  %16 = load ptr, ptr %15, align 8, !tbaa !57
  br label %18

17:                                               ; preds = %6, %2
  tail call void @abort() #29
  unreachable

18:                                               ; preds = %14, %35
  %19 = phi i1 [ true, %14 ], [ %38, %35 ]
  %20 = phi i64 [ 0, %14 ], [ %37, %35 ]
  %21 = phi i64 [ 0, %14 ], [ %36, %35 ]
  %22 = getelementptr inbounds i8, ptr %16, i64 %20
  %23 = load i8, ptr %22, align 1, !tbaa !6
  %24 = icmp eq i8 %23, 1
  br i1 %24, label %25, label %35

25:                                               ; preds = %18
  %26 = icmp eq i64 %21, %1
  br i1 %26, label %27, label %33

27:                                               ; preds = %25
  %28 = load ptr, ptr %0, align 8, !tbaa !56
  %29 = getelementptr inbounds i8, ptr %0, i64 32
  %30 = load i64, ptr %29, align 8, !tbaa !49
  %31 = mul nsw i64 %30, %20
  %32 = getelementptr inbounds i8, ptr %28, i64 %31
  br label %40

33:                                               ; preds = %25
  %34 = add nsw i64 %21, 1
  br label %35

35:                                               ; preds = %18, %33
  %36 = phi i64 [ %34, %33 ], [ %21, %18 ]
  %37 = add nuw nsw i64 %20, 1
  %38 = icmp slt i64 %37, %12
  %39 = icmp eq i64 %37, %12
  br i1 %39, label %40, label %18, !llvm.loop !61

40:                                               ; preds = %35, %10, %27
  %41 = phi i1 [ %19, %27 ], [ %13, %10 ], [ %38, %35 ]
  %42 = phi ptr [ %32, %27 ], [ undef, %10 ], [ undef, %35 ]
  br i1 %41, label %44, label %43

43:                                               ; preds = %40
  tail call void @abort() #29
  unreachable

44:                                               ; preds = %40
  ret ptr %42
}

; Function Attrs: mustprogress uwtable(sync)
define range(i64 0, 2) i64 @cy_set_contains(ptr noundef readonly %0, ptr noundef %1) local_unnamed_addr #0 {
  %3 = alloca i64, align 8
  %4 = icmp ne ptr %0, null
  %5 = icmp ne ptr %1, null
  %6 = and i1 %4, %5
  br i1 %6, label %8, label %7

7:                                                ; preds = %2
  tail call void @abort() #29
  unreachable

8:                                                ; preds = %2
  call void @llvm.lifetime.start.p0(i64 8, ptr nonnull %3) #26
  store i64 0, ptr %3, align 8, !tbaa !41
  %9 = load ptr, ptr %0, align 8, !tbaa !56
  %10 = getelementptr inbounds i8, ptr %0, i64 8
  %11 = load ptr, ptr %10, align 8, !tbaa !57
  %12 = getelementptr inbounds i8, ptr %0, i64 24
  %13 = load i64, ptr %12, align 8, !tbaa !55
  %14 = getelementptr inbounds i8, ptr %0, i64 32
  %15 = load i64, ptr %14, align 8, !tbaa !49
  %16 = getelementptr inbounds i8, ptr %0, i64 40
  %17 = load i64, ptr %16, align 8, !tbaa !51
  %18 = getelementptr inbounds i8, ptr %0, i64 48
  %19 = load ptr, ptr %18, align 8, !tbaa !52
  %20 = getelementptr inbounds i8, ptr %0, i64 56
  %21 = load ptr, ptr %20, align 8, !tbaa !53
  %22 = call fastcc i64 @_ZL13cy_probe_slotPcPhxxxPFyPKvEPFxS2_S2_ES2_Px(ptr noundef %9, ptr noundef %11, i64 noundef %13, i64 noundef %15, i64 noundef %17, ptr noundef %19, ptr noundef %21, ptr noundef nonnull %1, ptr noundef nonnull %3)
  %23 = load i64, ptr %3, align 8, !tbaa !41
  %24 = icmp ne i64 %23, 0
  %25 = zext i1 %24 to i64
  call void @llvm.lifetime.end.p0(i64 8, ptr nonnull %3) #26
  ret i64 %25
}

; Function Attrs: mustprogress uwtable(sync)
define range(i64 0, 2) i64 @cy_set_remove(ptr noundef %0, ptr noundef %1) local_unnamed_addr #0 {
  %3 = alloca i64, align 8
  %4 = icmp ne ptr %0, null
  %5 = icmp ne ptr %1, null
  %6 = and i1 %4, %5
  br i1 %6, label %8, label %7

7:                                                ; preds = %2
  tail call void @abort() #29
  unreachable

8:                                                ; preds = %2
  call void @llvm.lifetime.start.p0(i64 8, ptr nonnull %3) #26
  store i64 0, ptr %3, align 8, !tbaa !41
  %9 = load ptr, ptr %0, align 8, !tbaa !56
  %10 = getelementptr inbounds i8, ptr %0, i64 8
  %11 = load ptr, ptr %10, align 8, !tbaa !57
  %12 = getelementptr inbounds i8, ptr %0, i64 24
  %13 = load i64, ptr %12, align 8, !tbaa !55
  %14 = getelementptr inbounds i8, ptr %0, i64 32
  %15 = load i64, ptr %14, align 8, !tbaa !49
  %16 = getelementptr inbounds i8, ptr %0, i64 40
  %17 = load i64, ptr %16, align 8, !tbaa !51
  %18 = getelementptr inbounds i8, ptr %0, i64 48
  %19 = load ptr, ptr %18, align 8, !tbaa !52
  %20 = getelementptr inbounds i8, ptr %0, i64 56
  %21 = load ptr, ptr %20, align 8, !tbaa !53
  %22 = call fastcc i64 @_ZL13cy_probe_slotPcPhxxxPFyPKvEPFxS2_S2_ES2_Px(ptr noundef %9, ptr noundef %11, i64 noundef %13, i64 noundef %15, i64 noundef %17, ptr noundef %19, ptr noundef %21, ptr noundef nonnull %1, ptr noundef nonnull %3)
  %23 = load i64, ptr %3, align 8, !tbaa !41
  %24 = icmp eq i64 %23, 0
  br i1 %24, label %40, label %25

25:                                               ; preds = %8
  %26 = getelementptr inbounds i8, ptr %0, i64 64
  %27 = load ptr, ptr %26, align 8, !tbaa !54
  %28 = icmp eq ptr %27, null
  br i1 %28, label %34, label %29

29:                                               ; preds = %25
  %30 = load ptr, ptr %0, align 8, !tbaa !56
  %31 = load i64, ptr %14, align 8, !tbaa !49
  %32 = mul nsw i64 %31, %22
  %33 = getelementptr inbounds i8, ptr %30, i64 %32
  tail call void %27(ptr noundef %33)
  br label %34

34:                                               ; preds = %29, %25
  %35 = load ptr, ptr %10, align 8, !tbaa !57
  %36 = getelementptr inbounds i8, ptr %35, i64 %22
  store i8 2, ptr %36, align 1, !tbaa !6
  %37 = getelementptr inbounds i8, ptr %0, i64 16
  %38 = load i64, ptr %37, align 8, !tbaa !59
  %39 = add nsw i64 %38, -1
  store i64 %39, ptr %37, align 8, !tbaa !59
  br label %40

40:                                               ; preds = %8, %34
  %41 = phi i64 [ 1, %34 ], [ 0, %8 ]
  call void @llvm.lifetime.end.p0(i64 8, ptr nonnull %3) #26
  ret i64 %41
}

; Function Attrs: mustprogress nounwind uwtable(sync)
define i64 @cy_set_len(ptr noundef readonly %0) local_unnamed_addr #2 {
  %2 = icmp eq ptr %0, null
  br i1 %2, label %3, label %4

3:                                                ; preds = %1
  tail call void @abort() #29
  unreachable

4:                                                ; preds = %1
  %5 = getelementptr inbounds i8, ptr %0, i64 16
  %6 = load i64, ptr %5, align 8, !tbaa !59
  ret i64 %6
}

; Function Attrs: mustprogress nounwind uwtable(sync)
define noalias noundef ptr @cy_list_create(i64 noundef %0) local_unnamed_addr #2 {
  %2 = icmp slt i64 %0, 1
  br i1 %2, label %3, label %4

3:                                                ; preds = %1
  tail call void @abort() #29
  unreachable

4:                                                ; preds = %1
  %5 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #27
  %6 = icmp eq ptr %5, null
  br i1 %6, label %7, label %8

7:                                                ; preds = %4
  tail call void @abort() #29
  unreachable

8:                                                ; preds = %4
  %9 = getelementptr inbounds i8, ptr %5, i64 24
  tail call void @llvm.memset.p0.i64(ptr noundef nonnull align 8 dereferenceable(24) %5, i8 0, i64 24, i1 false)
  store i64 %0, ptr %9, align 8, !tbaa !62
  ret ptr %5
}

; Function Attrs: mustprogress nounwind willreturn uwtable(sync)
define void @cy_list_free(ptr noundef %0) local_unnamed_addr #16 {
  %2 = icmp eq ptr %0, null
  br i1 %2, label %5, label %3

3:                                                ; preds = %1
  %4 = load ptr, ptr %0, align 8, !tbaa !64
  tail call void @free(ptr noundef %4)
  tail call void @free(ptr noundef %0)
  br label %5

5:                                                ; preds = %1, %3
  ret void
}

; Function Attrs: mustprogress nounwind uwtable(sync)
define void @cy_list_append(ptr noundef %0, ptr noundef readonly %1) local_unnamed_addr #2 {
  %3 = icmp ne ptr %0, null
  %4 = icmp ne ptr %1, null
  %5 = and i1 %3, %4
  br i1 %5, label %7, label %6

6:                                                ; preds = %2
  tail call void @abort() #29
  unreachable

7:                                                ; preds = %2
  %8 = getelementptr inbounds i8, ptr %0, i64 8
  %9 = load i64, ptr %8, align 8, !tbaa !65
  %10 = getelementptr inbounds i8, ptr %0, i64 16
  %11 = load i64, ptr %10, align 8, !tbaa !66
  %12 = icmp eq i64 %9, %11
  br i1 %12, label %13, label %29

13:                                               ; preds = %7
  %14 = icmp eq i64 %11, 0
  %15 = select i1 %14, i64 4, i64 %11
  br label %16

16:                                               ; preds = %16, %13
  %17 = phi i64 [ %15, %13 ], [ %19, %16 ]
  %18 = icmp sgt i64 %17, %9
  %19 = shl nsw i64 %17, 1
  br i1 %18, label %20, label %16, !llvm.loop !67

20:                                               ; preds = %16
  %21 = load ptr, ptr %0, align 8, !tbaa !64
  %22 = getelementptr inbounds i8, ptr %0, i64 24
  %23 = load i64, ptr %22, align 8, !tbaa !62
  %24 = mul nsw i64 %23, %17
  %25 = tail call ptr @realloc(ptr noundef %21, i64 noundef %24) #31
  %26 = icmp eq ptr %25, null
  br i1 %26, label %27, label %28

27:                                               ; preds = %20
  tail call void @abort() #29
  unreachable

28:                                               ; preds = %20
  store ptr %25, ptr %0, align 8, !tbaa !64
  store i64 %17, ptr %10, align 8, !tbaa !66
  br label %29

29:                                               ; preds = %28, %7
  %30 = load ptr, ptr %0, align 8, !tbaa !64
  %31 = load i64, ptr %8, align 8, !tbaa !65
  %32 = getelementptr inbounds i8, ptr %0, i64 24
  %33 = load i64, ptr %32, align 8, !tbaa !62
  %34 = mul nsw i64 %33, %31
  %35 = getelementptr inbounds i8, ptr %30, i64 %34
  tail call void @llvm.memcpy.p0.p0.i64(ptr align 1 %35, ptr nonnull align 1 %1, i64 %33, i1 false)
  %36 = load i64, ptr %8, align 8, !tbaa !65
  %37 = add nsw i64 %36, 1
  store i64 %37, ptr %8, align 8, !tbaa !65
  ret void
}

; Function Attrs: mustprogress nounwind uwtable(sync)
define ptr @cy_list_get_ref(ptr noundef readonly %0, i64 noundef %1) local_unnamed_addr #2 {
  %3 = icmp eq ptr %0, null
  %4 = icmp slt i64 %1, 0
  %5 = or i1 %3, %4
  br i1 %5, label %10, label %6

6:                                                ; preds = %2
  %7 = getelementptr inbounds i8, ptr %0, i64 8
  %8 = load i64, ptr %7, align 8, !tbaa !65
  %9 = icmp sgt i64 %8, %1
  br i1 %9, label %11, label %10

10:                                               ; preds = %6, %2
  tail call void @abort() #29
  unreachable

11:                                               ; preds = %6
  %12 = load ptr, ptr %0, align 8, !tbaa !64
  %13 = getelementptr inbounds i8, ptr %0, i64 24
  %14 = load i64, ptr %13, align 8, !tbaa !62
  %15 = mul nsw i64 %14, %1
  %16 = getelementptr inbounds i8, ptr %12, i64 %15
  ret ptr %16
}

; Function Attrs: mustprogress nounwind uwtable(sync)
define i64 @cy_list_len(ptr noundef readonly %0) local_unnamed_addr #2 {
  %2 = icmp eq ptr %0, null
  br i1 %2, label %3, label %4

3:                                                ; preds = %1
  tail call void @abort() #29
  unreachable

4:                                                ; preds = %1
  %5 = getelementptr inbounds i8, ptr %0, i64 8
  %6 = load i64, ptr %5, align 8, !tbaa !65
  ret i64 %6
}

; Function Attrs: mustprogress nounwind uwtable(sync)
define noalias noundef ptr @cy_list_slice(ptr noundef readonly %0, i64 noundef %1, i64 noundef %2, i64 noundef %3, i64 noundef %4, i64 noundef %5) local_unnamed_addr #2 {
  %7 = icmp eq ptr %0, null
  %8 = icmp eq i64 %3, 0
  %9 = or i1 %7, %8
  br i1 %9, label %10, label %11

10:                                               ; preds = %6
  tail call void @abort() #29
  unreachable

11:                                               ; preds = %6
  %12 = getelementptr inbounds i8, ptr %0, i64 8
  %13 = load i64, ptr %12, align 8, !tbaa !65
  %14 = icmp eq i64 %4, 0
  %15 = icmp sgt i64 %3, 0
  %16 = add nsw i64 %13, -1
  %17 = select i1 %15, i64 0, i64 %16
  %18 = select i1 %14, i64 %17, i64 %1
  %19 = icmp ne i64 %5, 0
  %20 = select i1 %15, i64 %13, i64 -1
  %21 = select i1 %19, i64 %2, i64 %20
  %22 = icmp slt i64 %18, 0
  %23 = select i1 %22, i64 %13, i64 0
  %24 = add nsw i64 %23, %18
  %25 = icmp slt i64 %21, 0
  %26 = select i1 %19, i1 %25, i1 false
  %27 = select i1 %26, i64 %13, i64 0
  %28 = add nsw i64 %27, %21
  br i1 %15, label %29, label %34

29:                                               ; preds = %11
  %30 = tail call i64 @llvm.smax.i64(i64 %24, i64 0)
  %31 = tail call i64 @llvm.smin.i64(i64 %30, i64 %13)
  %32 = tail call i64 @llvm.smax.i64(i64 %28, i64 0)
  %33 = tail call i64 @llvm.smin.i64(i64 %32, i64 %13)
  br label %41

34:                                               ; preds = %11
  %35 = tail call i64 @llvm.smax.i64(i64 %24, i64 -1)
  %36 = icmp slt i64 %35, %13
  %37 = select i1 %36, i64 %35, i64 %16
  %38 = tail call i64 @llvm.smax.i64(i64 %28, i64 -1)
  %39 = icmp slt i64 %38, %13
  %40 = select i1 %39, i64 %38, i64 %16
  br label %41

41:                                               ; preds = %34, %29
  %42 = phi i64 [ %31, %29 ], [ %37, %34 ]
  %43 = phi i64 [ %33, %29 ], [ %40, %34 ]
  %44 = getelementptr inbounds i8, ptr %0, i64 24
  %45 = load i64, ptr %44, align 8, !tbaa !62
  %46 = icmp slt i64 %45, 1
  br i1 %46, label %47, label %48

47:                                               ; preds = %41
  tail call void @abort() #29
  unreachable

48:                                               ; preds = %41
  %49 = tail call dereferenceable_or_null(32) ptr @malloc(i64 noundef 32) #27
  %50 = icmp eq ptr %49, null
  br i1 %50, label %51, label %52

51:                                               ; preds = %48
  tail call void @abort() #29
  unreachable

52:                                               ; preds = %48
  %53 = getelementptr inbounds i8, ptr %49, i64 24
  tail call void @llvm.memset.p0.i64(ptr noundef nonnull align 8 dereferenceable(24) %49, i8 0, i64 24, i1 false)
  store i64 %45, ptr %53, align 8, !tbaa !62
  br i1 %15, label %59, label %54

54:                                               ; preds = %52
  %55 = icmp sgt i64 %42, %43
  br i1 %55, label %56, label %130

56:                                               ; preds = %54
  %57 = getelementptr inbounds i8, ptr %49, i64 8
  %58 = getelementptr inbounds i8, ptr %49, i64 16
  br label %97

59:                                               ; preds = %52
  %60 = icmp slt i64 %42, %43
  br i1 %60, label %61, label %130

61:                                               ; preds = %59
  %62 = getelementptr inbounds i8, ptr %49, i64 8
  %63 = getelementptr inbounds i8, ptr %49, i64 16
  br label %64

64:                                               ; preds = %61, %90
  %65 = phi i64 [ %42, %61 ], [ %95, %90 ]
  %66 = load ptr, ptr %0, align 8, !tbaa !64
  %67 = load i64, ptr %44, align 8, !tbaa !62
  %68 = mul nsw i64 %67, %65
  %69 = getelementptr inbounds i8, ptr %66, i64 %68
  %70 = icmp eq ptr %66, null
  br i1 %70, label %71, label %72

71:                                               ; preds = %64
  tail call void @abort() #29
  unreachable

72:                                               ; preds = %64
  %73 = load i64, ptr %62, align 8, !tbaa !65
  %74 = load i64, ptr %63, align 8, !tbaa !66
  %75 = icmp eq i64 %73, %74
  br i1 %75, label %76, label %90

76:                                               ; preds = %72
  %77 = icmp eq i64 %74, 0
  %78 = select i1 %77, i64 4, i64 %74
  br label %79

79:                                               ; preds = %79, %76
  %80 = phi i64 [ %78, %76 ], [ %82, %79 ]
  %81 = icmp sgt i64 %80, %73
  %82 = shl nsw i64 %80, 1
  br i1 %81, label %83, label %79, !llvm.loop !67

83:                                               ; preds = %79
  %84 = load ptr, ptr %49, align 8, !tbaa !64
  %85 = mul nsw i64 %80, %45
  %86 = tail call ptr @realloc(ptr noundef %84, i64 noundef %85) #31
  %87 = icmp eq ptr %86, null
  br i1 %87, label %88, label %89

88:                                               ; preds = %83
  tail call void @abort() #29
  unreachable

89:                                               ; preds = %83
  store ptr %86, ptr %49, align 8, !tbaa !64
  store i64 %80, ptr %63, align 8, !tbaa !66
  br label %90

90:                                               ; preds = %72, %89
  %91 = load ptr, ptr %49, align 8, !tbaa !64
  %92 = mul nsw i64 %73, %45
  %93 = getelementptr inbounds i8, ptr %91, i64 %92
  tail call void @llvm.memcpy.p0.p0.i64(ptr align 1 %93, ptr nonnull readonly align 1 %69, i64 %45, i1 false)
  %94 = add nsw i64 %73, 1
  store i64 %94, ptr %62, align 8, !tbaa !65
  %95 = add nsw i64 %65, %3
  %96 = icmp slt i64 %95, %43
  br i1 %96, label %64, label %130, !llvm.loop !68

97:                                               ; preds = %56, %123
  %98 = phi i64 [ %42, %56 ], [ %128, %123 ]
  %99 = load ptr, ptr %0, align 8, !tbaa !64
  %100 = load i64, ptr %44, align 8, !tbaa !62
  %101 = mul nsw i64 %100, %98
  %102 = getelementptr inbounds i8, ptr %99, i64 %101
  %103 = icmp eq ptr %99, null
  br i1 %103, label %104, label %105

104:                                              ; preds = %97
  tail call void @abort() #29
  unreachable

105:                                              ; preds = %97
  %106 = load i64, ptr %57, align 8, !tbaa !65
  %107 = load i64, ptr %58, align 8, !tbaa !66
  %108 = icmp eq i64 %106, %107
  br i1 %108, label %109, label %123

109:                                              ; preds = %105
  %110 = icmp eq i64 %107, 0
  %111 = select i1 %110, i64 4, i64 %107
  br label %112

112:                                              ; preds = %112, %109
  %113 = phi i64 [ %111, %109 ], [ %115, %112 ]
  %114 = icmp sgt i64 %113, %106
  %115 = shl nsw i64 %113, 1
  br i1 %114, label %116, label %112, !llvm.loop !67

116:                                              ; preds = %112
  %117 = load ptr, ptr %49, align 8, !tbaa !64
  %118 = mul nsw i64 %113, %45
  %119 = tail call ptr @realloc(ptr noundef %117, i64 noundef %118) #31
  %120 = icmp eq ptr %119, null
  br i1 %120, label %121, label %122

121:                                              ; preds = %116
  tail call void @abort() #29
  unreachable

122:                                              ; preds = %116
  store ptr %119, ptr %49, align 8, !tbaa !64
  store i64 %113, ptr %58, align 8, !tbaa !66
  br label %123

123:                                              ; preds = %105, %122
  %124 = load ptr, ptr %49, align 8, !tbaa !64
  %125 = mul nsw i64 %106, %45
  %126 = getelementptr inbounds i8, ptr %124, i64 %125
  tail call void @llvm.memcpy.p0.p0.i64(ptr align 1 %126, ptr nonnull readonly align 1 %102, i64 %45, i1 false)
  %127 = add nsw i64 %106, 1
  store i64 %127, ptr %57, align 8, !tbaa !65
  %128 = add nsw i64 %98, %3
  %129 = icmp sgt i64 %128, %43
  br i1 %129, label %97, label %130, !llvm.loop !69

130:                                              ; preds = %123, %90, %54, %59
  ret ptr %49
}

; Function Attrs: mustprogress nounwind uwtable(sync)
define void @cy_list_set_slice(ptr noundef %0, i64 noundef %1, i64 noundef %2, i64 noundef %3, i64 noundef %4, i64 noundef %5, ptr noundef readonly %6) local_unnamed_addr #2 {
  %8 = icmp ne ptr %0, null
  %9 = icmp ne ptr %6, null
  %10 = and i1 %8, %9
  br i1 %10, label %11, label %19

11:                                               ; preds = %7
  %12 = getelementptr inbounds i8, ptr %0, i64 24
  %13 = load i64, ptr %12, align 8, !tbaa !62
  %14 = getelementptr inbounds i8, ptr %6, i64 24
  %15 = load i64, ptr %14, align 8, !tbaa !62
  %16 = icmp ne i64 %13, %15
  %17 = icmp eq i64 %3, 0
  %18 = or i1 %17, %16
  br i1 %18, label %19, label %20

19:                                               ; preds = %11, %7
  tail call void @abort() #29
  unreachable

20:                                               ; preds = %11
  %21 = getelementptr inbounds i8, ptr %0, i64 8
  %22 = load i64, ptr %21, align 8, !tbaa !65
  %23 = icmp eq i64 %4, 0
  %24 = icmp sgt i64 %3, 0
  %25 = add nsw i64 %22, -1
  %26 = select i1 %24, i64 0, i64 %25
  %27 = select i1 %23, i64 %26, i64 %1
  %28 = icmp ne i64 %5, 0
  %29 = select i1 %24, i64 %22, i64 -1
  %30 = select i1 %28, i64 %2, i64 %29
  %31 = icmp slt i64 %27, 0
  %32 = select i1 %31, i64 %22, i64 0
  %33 = add nsw i64 %32, %27
  %34 = icmp slt i64 %30, 0
  %35 = select i1 %28, i1 %34, i1 false
  %36 = select i1 %35, i64 %22, i64 0
  %37 = add nsw i64 %36, %30
  br i1 %24, label %38, label %43

38:                                               ; preds = %20
  %39 = tail call i64 @llvm.smax.i64(i64 %33, i64 0)
  %40 = tail call i64 @llvm.smin.i64(i64 %39, i64 %22)
  %41 = tail call i64 @llvm.smax.i64(i64 %37, i64 0)
  %42 = tail call i64 @llvm.smin.i64(i64 %41, i64 %22)
  br label %50

43:                                               ; preds = %20
  %44 = tail call i64 @llvm.smax.i64(i64 %33, i64 -1)
  %45 = icmp slt i64 %44, %22
  %46 = select i1 %45, i64 %44, i64 %25
  %47 = tail call i64 @llvm.smax.i64(i64 %37, i64 -1)
  %48 = icmp slt i64 %47, %22
  %49 = select i1 %48, i64 %47, i64 %25
  br label %50

50:                                               ; preds = %43, %38
  %51 = phi i64 [ %40, %38 ], [ %46, %43 ]
  %52 = phi i64 [ %42, %38 ], [ %49, %43 ]
  %53 = getelementptr inbounds i8, ptr %6, i64 8
  %54 = load i64, ptr %53, align 8, !tbaa !65
  %55 = icmp sgt i64 %54, 0
  br i1 %55, label %56, label %63

56:                                               ; preds = %50
  %57 = mul nsw i64 %54, %15
  %58 = tail call ptr @malloc(i64 noundef %57) #27
  %59 = icmp eq ptr %58, null
  br i1 %59, label %60, label %61

60:                                               ; preds = %56
  tail call void @abort() #29
  unreachable

61:                                               ; preds = %56
  %62 = load ptr, ptr %6, align 8, !tbaa !64
  tail call void @llvm.memcpy.p0.p0.i64(ptr nonnull align 1 %58, ptr align 1 %62, i64 %57, i1 false)
  br label %63

63:                                               ; preds = %61, %50
  %64 = phi ptr [ %58, %61 ], [ null, %50 ]
  %65 = icmp eq i64 %3, 1
  br i1 %65, label %103, label %66

66:                                               ; preds = %63
  br i1 %24, label %69, label %67

67:                                               ; preds = %66
  %68 = icmp sgt i64 %51, %52
  br i1 %68, label %77, label %83

69:                                               ; preds = %66
  %70 = icmp slt i64 %51, %52
  br i1 %70, label %71, label %83

71:                                               ; preds = %69, %71
  %72 = phi i64 [ %75, %71 ], [ %51, %69 ]
  %73 = phi i64 [ %74, %71 ], [ 0, %69 ]
  %74 = add nuw nsw i64 %73, 1
  %75 = add nsw i64 %72, %3
  %76 = icmp slt i64 %75, %52
  br i1 %76, label %71, label %83, !llvm.loop !70

77:                                               ; preds = %67, %77
  %78 = phi i64 [ %81, %77 ], [ %51, %67 ]
  %79 = phi i64 [ %80, %77 ], [ 0, %67 ]
  %80 = add nuw nsw i64 %79, 1
  %81 = add nsw i64 %78, %3
  %82 = icmp sgt i64 %81, %52
  br i1 %82, label %77, label %83, !llvm.loop !71

83:                                               ; preds = %77, %71, %67, %69
  %84 = phi i64 [ 0, %69 ], [ 0, %67 ], [ %74, %71 ], [ %80, %77 ]
  %85 = icmp eq i64 %84, %54
  br i1 %85, label %86, label %89

86:                                               ; preds = %83
  %87 = load i64, ptr %53, align 8, !tbaa !65
  %88 = icmp sgt i64 %87, 0
  br i1 %88, label %90, label %144

89:                                               ; preds = %83
  tail call void @free(ptr noundef %64)
  tail call void @abort() #29
  unreachable

90:                                               ; preds = %86, %90
  %91 = phi i64 [ %99, %90 ], [ 0, %86 ]
  %92 = phi i64 [ %100, %90 ], [ %51, %86 ]
  %93 = load ptr, ptr %0, align 8, !tbaa !64
  %94 = load i64, ptr %12, align 8, !tbaa !62
  %95 = mul nsw i64 %94, %92
  %96 = getelementptr inbounds i8, ptr %93, i64 %95
  %97 = mul nsw i64 %94, %91
  %98 = getelementptr inbounds i8, ptr %64, i64 %97
  tail call void @llvm.memcpy.p0.p0.i64(ptr align 1 %96, ptr align 1 %98, i64 %94, i1 false)
  %99 = add nuw nsw i64 %91, 1
  %100 = add nsw i64 %92, %3
  %101 = load i64, ptr %53, align 8, !tbaa !65
  %102 = icmp slt i64 %99, %101
  br i1 %102, label %90, label %144, !llvm.loop !72

103:                                              ; preds = %63
  %104 = tail call i64 @llvm.smax.i64(i64 %52, i64 %51)
  %105 = add i64 %51, %22
  %106 = sub i64 %105, %104
  %107 = add nsw i64 %106, %54
  %108 = getelementptr inbounds i8, ptr %0, i64 16
  %109 = load i64, ptr %108, align 8, !tbaa !66
  %110 = icmp slt i64 %109, %107
  br i1 %110, label %111, label %125

111:                                              ; preds = %103
  %112 = icmp eq i64 %109, 0
  %113 = select i1 %112, i64 4, i64 %109
  br label %114

114:                                              ; preds = %114, %111
  %115 = phi i64 [ %113, %111 ], [ %117, %114 ]
  %116 = icmp slt i64 %115, %107
  %117 = shl nsw i64 %115, 1
  br i1 %116, label %114, label %118, !llvm.loop !67

118:                                              ; preds = %114
  %119 = load ptr, ptr %0, align 8, !tbaa !64
  %120 = mul nsw i64 %115, %13
  %121 = tail call ptr @realloc(ptr noundef %119, i64 noundef %120) #31
  %122 = icmp eq ptr %121, null
  br i1 %122, label %123, label %124

123:                                              ; preds = %118
  tail call void @abort() #29
  unreachable

124:                                              ; preds = %118
  store ptr %121, ptr %0, align 8, !tbaa !64
  store i64 %115, ptr %108, align 8, !tbaa !66
  br label %125

125:                                              ; preds = %103, %124
  %126 = load ptr, ptr %0, align 8, !tbaa !64
  %127 = load i64, ptr %12, align 8, !tbaa !62
  %128 = mul nsw i64 %127, %51
  %129 = getelementptr inbounds i8, ptr %126, i64 %128
  %130 = mul nsw i64 %127, %104
  %131 = getelementptr inbounds i8, ptr %126, i64 %130
  %132 = load i64, ptr %21, align 8, !tbaa !65
  %133 = sub nsw i64 %132, %104
  %134 = load i64, ptr %53, align 8, !tbaa !65
  %135 = mul nsw i64 %134, %127
  %136 = getelementptr inbounds i8, ptr %129, i64 %135
  %137 = mul nsw i64 %133, %127
  tail call void @llvm.memmove.p0.p0.i64(ptr align 1 %136, ptr align 1 %131, i64 %137, i1 false)
  %138 = load i64, ptr %53, align 8, !tbaa !65
  %139 = icmp sgt i64 %138, 0
  br i1 %139, label %140, label %143

140:                                              ; preds = %125
  %141 = load i64, ptr %12, align 8, !tbaa !62
  %142 = mul nsw i64 %141, %138
  tail call void @llvm.memcpy.p0.p0.i64(ptr align 1 %129, ptr align 1 %64, i64 %142, i1 false)
  br label %143

143:                                              ; preds = %140, %125
  store i64 %107, ptr %21, align 8, !tbaa !65
  br label %144

144:                                              ; preds = %90, %86, %143
  tail call void @free(ptr noundef %64)
  ret void
}

; Function Attrs: mustprogress nocallback nofree nounwind willreturn memory(argmem: readwrite)
declare void @llvm.memmove.p0.p0.i64(ptr nocapture writeonly, ptr nocapture readonly, i64, i1 immarg) #10

; Function Attrs: mustprogress nofree nounwind willreturn memory(inaccessiblemem: readwrite) uwtable(sync)
define noalias noundef ptr @cy_alloc(i64 noundef %0, i64 noundef %1) local_unnamed_addr #17 {
  %3 = icmp slt i64 %0, 1
  %4 = icmp slt i64 %1, 1
  %5 = or i1 %3, %4
  br i1 %5, label %9, label %6

6:                                                ; preds = %2
  %7 = mul i64 %1, %0
  %8 = tail call ptr @malloc(i64 noundef %7) #27
  br label %9

9:                                                ; preds = %2, %6
  %10 = phi ptr [ %8, %6 ], [ null, %2 ]
  ret ptr %10
}

; Function Attrs: mustprogress nounwind willreturn memory(argmem: readwrite, inaccessiblemem: readwrite) uwtable(sync)
define void @cy_dealloc(ptr nocapture noundef %0) local_unnamed_addr #18 {
  tail call void @free(ptr noundef %0)
  ret void
}

; Function Attrs: mustprogress nofree uwtable(sync)
define ptr @cy_type_object_owned_result_alloc(ptr noundef writeonly %0, ptr noundef %1) local_unnamed_addr #19 {
  %3 = alloca ptr, align 8
  %4 = icmp eq ptr %0, null
  br i1 %4, label %32, label %5

5:                                                ; preds = %2
  %6 = getelementptr inbounds i8, ptr %0, i64 8
  %7 = getelementptr inbounds i8, ptr %0, i64 16
  %8 = icmp eq ptr %1, null
  tail call void @llvm.memset.p0.i64(ptr noundef nonnull align 8 dereferenceable(24) %0, i8 0, i64 24, i1 false)
  br i1 %8, label %32, label %9

9:                                                ; preds = %5
  %10 = load i64, ptr %1, align 8, !tbaa !73
  %11 = icmp eq i64 %10, 1
  br i1 %11, label %12, label %32

12:                                               ; preds = %9
  %13 = getelementptr inbounds i8, ptr %1, i64 16
  %14 = load i64, ptr %13, align 8, !tbaa !75
  %15 = icmp slt i64 %14, 1
  br i1 %15, label %32, label %16

16:                                               ; preds = %12
  %17 = getelementptr inbounds i8, ptr %1, i64 24
  %18 = load i64, ptr %17, align 8, !tbaa !76
  %19 = icmp slt i64 %18, 1
  %20 = add nuw i64 %18, 9223372036854775807
  %21 = and i64 %20, %18
  %22 = icmp ne i64 %21, 0
  %23 = select i1 %19, i1 true, i1 %22
  br i1 %23, label %32, label %24

24:                                               ; preds = %16
  %25 = tail call i64 @llvm.umax.i64(i64 %18, i64 8)
  call void @llvm.lifetime.start.p0(i64 8, ptr nonnull %3) #26
  store ptr null, ptr %3, align 8, !tbaa !77
  %26 = call i32 @posix_memalign(ptr noundef nonnull %3, i64 noundef %25, i64 noundef %14)
  %27 = icmp eq i32 %26, 0
  br i1 %27, label %28, label %30

28:                                               ; preds = %24
  store i64 0, ptr %0, align 8, !tbaa !78
  %29 = load ptr, ptr %3, align 8, !tbaa !77
  store ptr %29, ptr %6, align 8, !tbaa !80
  store ptr %1, ptr %7, align 8, !tbaa !81
  br label %30

30:                                               ; preds = %24, %28
  %31 = phi ptr [ %29, %28 ], [ null, %24 ]
  call void @llvm.lifetime.end.p0(i64 8, ptr nonnull %3) #26
  br label %32

32:                                               ; preds = %5, %9, %12, %16, %2, %30
  %33 = phi ptr [ %31, %30 ], [ null, %2 ], [ null, %16 ], [ null, %12 ], [ null, %9 ], [ null, %5 ]
  ret ptr %33
}

; Function Attrs: nofree
declare i32 @posix_memalign(ptr noundef, i64 noundef, i64 noundef) local_unnamed_addr #20

; Function Attrs: mustprogress uwtable(sync)
define void @cy_type_object_owned_result_destroy(ptr noundef %0) local_unnamed_addr #0 {
  %2 = icmp eq ptr %0, null
  br i1 %2, label %20, label %3

3:                                                ; preds = %1
  %4 = getelementptr inbounds i8, ptr %0, i64 8
  %5 = load ptr, ptr %4, align 8, !tbaa !80
  %6 = getelementptr inbounds i8, ptr %0, i64 16
  %7 = load ptr, ptr %6, align 8, !tbaa !81
  %8 = load i64, ptr %0, align 8, !tbaa !78
  %9 = icmp ne i64 %8, 0
  %10 = icmp ne ptr %5, null
  %11 = select i1 %9, i1 %10, i1 false
  %12 = icmp ne ptr %7, null
  %13 = select i1 %11, i1 %12, i1 false
  br i1 %13, label %14, label %19

14:                                               ; preds = %3
  %15 = getelementptr inbounds i8, ptr %7, i64 32
  %16 = load ptr, ptr %15, align 8, !tbaa !82
  %17 = icmp eq ptr %16, null
  br i1 %17, label %19, label %18

18:                                               ; preds = %14
  tail call void %16(ptr noundef nonnull %5)
  br label %19

19:                                               ; preds = %18, %14, %3
  tail call void @free(ptr noundef %5)
  tail call void @llvm.memset.p0.i64(ptr noundef nonnull align 8 dereferenceable(24) %0, i8 0, i64 24, i1 false)
  br label %20

20:                                               ; preds = %1, %19
  ret void
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable(sync)
define [2 x i64] @cy_make_vref(ptr noundef %0, ptr noundef %1) local_unnamed_addr #9 {
  %3 = ptrtoint ptr %0 to i64
  %4 = insertvalue [2 x i64] poison, i64 %3, 0
  %5 = ptrtoint ptr %1 to i64
  %6 = insertvalue [2 x i64] %4, i64 %5, 1
  ret [2 x i64] %6
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable(sync)
define ptr @cy_vref_object([2 x i64] %0) local_unnamed_addr #9 {
  %2 = extractvalue [2 x i64] %0, 0
  %3 = inttoptr i64 %2 to ptr
  ret ptr %3
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable(sync)
define ptr @cy_vref_vtable([2 x i64] %0) local_unnamed_addr #9 {
  %2 = extractvalue [2 x i64] %0, 1
  %3 = inttoptr i64 %2 to ptr
  ret ptr %3
}

; Function Attrs: mustprogress noreturn nounwind uwtable(sync)
define void @cy_panic_null_ref() local_unnamed_addr #21 {
  tail call void @abort() #29
  unreachable
}

; Function Attrs: mustprogress nofree nounwind willreturn allockind("alloc,zeroed") allocsize(0,1) memory(inaccessiblemem: readwrite)
declare noalias noundef ptr @calloc(i64 noundef, i64 noundef) local_unnamed_addr #22

; Function Attrs: mustprogress nofree nounwind willreturn memory(argmem: read)
declare i32 @memcmp(ptr nocapture noundef, ptr nocapture noundef, i64 noundef) local_unnamed_addr #23

; Function Attrs: mustprogress nounwind willreturn allockind("realloc") allocsize(1) memory(argmem: readwrite, inaccessiblemem: readwrite)
declare noalias noundef ptr @realloc(ptr allocptr nocapture noundef, i64 noundef) local_unnamed_addr #24

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i32 @llvm.smax.i32(i32, i32) #25

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i64 @llvm.umax.i64(i64, i64) #25

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i64 @llvm.abs.i64(i64, i1 immarg) #25

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i8 @llvm.abs.i8(i8, i1 immarg) #25

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i16 @llvm.abs.i16(i16, i1 immarg) #25

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i32 @llvm.abs.i32(i32, i1 immarg) #25

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i64 @llvm.smax.i64(i64, i64) #25

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i64 @llvm.smin.i64(i64, i64) #25

attributes #0 = { mustprogress uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #1 = { "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #2 = { mustprogress nounwind uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #3 = { mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }
attributes #4 = { nounwind "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #5 = { mustprogress nofree nounwind memory(readwrite, argmem: none) uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #6 = { mustprogress nofree nounwind uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #7 = { mustprogress nofree nounwind willreturn allockind("alloc,uninitialized") allocsize(0) memory(inaccessiblemem: readwrite) "alloc-family"="malloc" "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #8 = { nofree nounwind "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #9 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #10 = { mustprogress nocallback nofree nounwind willreturn memory(argmem: readwrite) }
attributes #11 = { mustprogress noreturn uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #12 = { mustprogress nocallback nofree nounwind willreturn memory(argmem: write) }
attributes #13 = { mustprogress nofree norecurse nosync nounwind willreturn memory(argmem: read) uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #14 = { cold noreturn nounwind "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #15 = { mustprogress nounwind willreturn allockind("free") memory(argmem: readwrite, inaccessiblemem: readwrite) "alloc-family"="malloc" "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #16 = { mustprogress nounwind willreturn uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #17 = { mustprogress nofree nounwind willreturn memory(inaccessiblemem: readwrite) uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #18 = { mustprogress nounwind willreturn memory(argmem: readwrite, inaccessiblemem: readwrite) uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #19 = { mustprogress nofree uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #20 = { nofree "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #21 = { mustprogress noreturn nounwind uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #22 = { mustprogress nofree nounwind willreturn allockind("alloc,zeroed") allocsize(0,1) memory(inaccessiblemem: readwrite) "alloc-family"="malloc" "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #23 = { mustprogress nofree nounwind willreturn memory(argmem: read) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #24 = { mustprogress nounwind willreturn allockind("realloc") allocsize(1) memory(argmem: readwrite, inaccessiblemem: readwrite) "alloc-family"="malloc" "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #25 = { nocallback nofree nosync nounwind speculatable willreturn memory(none) }
attributes #26 = { nounwind }
attributes #27 = { allocsize(0) }
attributes #28 = { noreturn }
attributes #29 = { cold noreturn nounwind }
attributes #30 = { allocsize(0,1) }
attributes #31 = { allocsize(1) }

!llvm.module.flags = !{!0, !1, !2, !3, !4}
!llvm.ident = !{!5}

!0 = !{i32 2, !"SDK Version", [2 x i32] [i32 26, i32 2]}
!1 = !{i32 1, !"wchar_size", i32 4}
!2 = !{i32 8, !"PIC Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 1}
!4 = !{i32 7, !"frame-pointer", i32 1}
!5 = !{!"Apple clang version 17.0.0 (clang-1700.6.4.2)"}
!6 = !{!7, !7, i64 0}
!7 = !{!"omnipotent char", !8, i64 0}
!8 = !{!"Simple C++ TBAA"}
!9 = distinct !{!9, !10, !11}
!10 = !{!"llvm.loop.mustprogress"}
!11 = !{!"llvm.loop.unroll.disable"}
!12 = distinct !{!12, !10, !11}
!13 = !{!14, !15, i64 0}
!14 = !{!"_ZTS22cy_eh_exception_object", !15, i64 0, !16, i64 8, !17, i64 24}
!15 = !{!"long long", !7, i64 0}
!16 = !{!"_ZTSN22cy_eh_exception_objectUt_E", !17, i64 0, !15, i64 8}
!17 = !{!"any pointer", !7, i64 0}
!18 = !{!19, !15, i64 0}
!19 = !{!"_ZTS20cy_runtime_exception", !15, i64 0, !17, i64 8, !15, i64 16, !17, i64 24}
!20 = !{!14, !17, i64 8}
!21 = !{!19, !17, i64 8}
!22 = !{!14, !15, i64 16}
!23 = !{!19, !15, i64 16}
!24 = !{!14, !17, i64 24}
!25 = !{!19, !17, i64 24}
!26 = !{!27, !15, i64 40}
!27 = !{!"_ZTS14cy_dict_impl_t", !17, i64 0, !17, i64 8, !17, i64 16, !15, i64 24, !15, i64 32, !15, i64 40, !15, i64 48, !15, i64 56, !17, i64 64, !17, i64 72, !17, i64 80}
!28 = !{!27, !15, i64 48}
!29 = !{!27, !15, i64 56}
!30 = !{!27, !17, i64 64}
!31 = !{!27, !17, i64 72}
!32 = !{!27, !17, i64 80}
!33 = !{!27, !15, i64 32}
!34 = !{!27, !17, i64 0}
!35 = !{!27, !17, i64 8}
!36 = !{!27, !17, i64 16}
!37 = distinct !{!37, !10, !11}
!38 = !{!27, !15, i64 24}
!39 = distinct !{!39, !10, !11}
!40 = distinct !{!40, !10, !11}
!41 = !{!15, !15, i64 0}
!42 = !{!43, !17, i64 0}
!43 = !{!"_ZTS12cy_str_key_t", !17, i64 0, !15, i64 8}
!44 = !{!43, !15, i64 8}
!45 = distinct !{!45, !10, !11}
!46 = distinct !{!46, !10, !11}
!47 = distinct !{!47, !10, !11}
!48 = distinct !{!48, !10, !11}
!49 = !{!50, !15, i64 32}
!50 = !{!"_ZTS13cy_set_impl_t", !17, i64 0, !17, i64 8, !15, i64 16, !15, i64 24, !15, i64 32, !15, i64 40, !17, i64 48, !17, i64 56, !17, i64 64}
!51 = !{!50, !15, i64 40}
!52 = !{!50, !17, i64 48}
!53 = !{!50, !17, i64 56}
!54 = !{!50, !17, i64 64}
!55 = !{!50, !15, i64 24}
!56 = !{!50, !17, i64 0}
!57 = !{!50, !17, i64 8}
!58 = distinct !{!58, !10, !11}
!59 = !{!50, !15, i64 16}
!60 = distinct !{!60, !10, !11}
!61 = distinct !{!61, !10, !11}
!62 = !{!63, !15, i64 24}
!63 = !{!"_ZTS14cy_list_impl_t", !17, i64 0, !15, i64 8, !15, i64 16, !15, i64 24}
!64 = !{!63, !17, i64 0}
!65 = !{!63, !15, i64 8}
!66 = !{!63, !15, i64 16}
!67 = distinct !{!67, !10, !11}
!68 = distinct !{!68, !10, !11}
!69 = distinct !{!69, !10, !11}
!70 = distinct !{!70, !10, !11}
!71 = distinct !{!71, !10, !11}
!72 = distinct !{!72, !10, !11}
!73 = !{!74, !15, i64 0}
!74 = !{!"_ZTS30cy_type_object_result_layout_t", !15, i64 0, !15, i64 8, !15, i64 16, !15, i64 24, !17, i64 32}
!75 = !{!74, !15, i64 16}
!76 = !{!74, !15, i64 24}
!77 = !{!17, !17, i64 0}
!78 = !{!79, !15, i64 0}
!79 = !{!"_ZTS29cy_type_object_owned_result_t", !15, i64 0, !17, i64 8, !17, i64 16}
!80 = !{!79, !17, i64 8}
!81 = !{!79, !17, i64 16}
!82 = !{!74, !17, i64 32}
